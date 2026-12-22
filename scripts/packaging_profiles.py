"""Prepare Telegram's *self-signed test fixtures* for AyGraam's local Bazel packaging.

These are not Apple provisioning profiles and cannot authorize installation.
ESign must replace the build-only signatures and profiles using the user's
valid signing identity. No personal certificate or profile goes through here.
"""
import argparse
import datetime
import json
import pathlib
import plistlib
import shutil
import subprocess
import tempfile

ORIGINAL_ID = "ph.telegra.Telegraph"


def openssl(*args, data=None):
    return subprocess.run(["openssl", *map(str, args)], input=data,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          check=True).stdout


def replace_id(value, bundle):
    if isinstance(value, str):
        return value.replace(ORIGINAL_ID, bundle)
    if isinstance(value, list):
        return [replace_id(item, bundle) for item in value]
    if isinstance(value, dict):
        return {key: replace_id(item, bundle) for key, item in value.items()}
    return value


def prepare_fixture(profile, team, bundle, now):
    original_prefix = team + "." + ORIGINAL_ID
    identifier = profile["Entitlements"]["application-identifier"]
    if identifier != original_prefix and not identifier.startswith(original_prefix + "."):
        raise ValueError("Not an upstream Telegram fixture: " + identifier)
    if profile.get("TeamIdentifier") != [team]:
        raise ValueError("Unexpected fixture team")
    certs = profile.get("DeveloperCertificates", [])
    if not certs:
        raise ValueError("Missing self-signed build certificate")
    for cert in certs:
        # The upstream fake-codesigning cert explicitly includes OU=SELFSIGNED.
        # Refuse to alter legitimate device/distribution profiles.
        subject = openssl("x509", "-inform", "DER", "-noout", "-subject",
                          "-nameopt", "RFC2253", data=cert).decode()
        if "OU=SELFSIGNED" not in subject:
            raise ValueError("Refusing a profile that is not an upstream self-signed fixture")
    output = dict(profile)
    output["Entitlements"] = replace_id(profile["Entitlements"], bundle)
    output["Name"] = "AyGraam local build fixture " + output["Entitlements"]["application-identifier"]
    output["CreationDate"] = now
    output["ExpirationDate"] = now + datetime.timedelta(days=7)
    output["TimeToLive"] = 7
    return output


def prepare(upstream, config_path, output):
    config = json.loads(config_path.read_text())
    team, bundle = config["team_id"], config["bundle_id"]
    source = upstream / "build-system/fake-codesigning"
    original_profiles = sorted((source / "profiles").glob("*.mobileprovision"))
    if not original_profiles:
        raise ValueError("Upstream has no build-only profiles")
    output.mkdir(parents=True, exist_ok=False)
    shutil.copytree(source / "certs", output / "certs")
    profiles = output / "profiles"
    profiles.mkdir()
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None, microsecond=0)
    identifiers = set()
    with tempfile.TemporaryDirectory() as folder:
        key = pathlib.Path(folder) / "key.pem"
        cert = pathlib.Path(folder) / "cert.pem"
        openssl("req", "-newkey", "rsa:2048", "-nodes", "-x509", "-days", "8",
                "-subj", "/CN=AyGraam local packaging test fixture",
                "-keyout", key, "-out", cert)
        for original in original_profiles:
            raw = openssl("smime", "-verify", "-noverify", "-inform", "DER", "-in", original)
            profile = prepare_fixture(plistlib.loads(raw), team, bundle, now)
            identifier = profile["Entitlements"]["application-identifier"]
            if identifier in identifiers:
                raise ValueError("Duplicate fixture identifier " + identifier)
            identifiers.add(identifier)
            target = profiles / original.name
            openssl("smime", "-sign", "-nodetach", "-binary", "-signer", cert,
                    "-inkey", key, "-outform", "DER", "-out", target,
                    data=plistlib.dumps(profile))
            decoded = openssl("smime", "-verify", "-noverify", "-inform", "DER", "-in", target)
            if plistlib.loads(decoded) != profile:
                raise ValueError("Build fixture round trip failed")
            print("Prepared build-only fixture:", original.name)
    if team + "." + bundle not in identifiers:
        raise ValueError("No main app build fixture")
    print("Local packaging fixtures prepared:", len(identifiers))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for argument in ("upstream", "config", "output"):
        parser.add_argument(argument, type=pathlib.Path)
    args = parser.parse_args()
    prepare(args.upstream, args.config, args.output)
