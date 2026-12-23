"""Check recovery packaging, not the device signature (ESign replaces it)."""
import argparse
import pathlib
import plistlib
import re
import zipfile


def verify(path, expected_name, expected_id, expected_build):
    with zipfile.ZipFile(path) as z:
        files = set(z.namelist())
        roots = sorted(p for p in files if re.fullmatch(r"Payload/[^/]+\.app/Info\.plist", p))
        if len(roots) != 1:
            raise ValueError("Expected one main app")
        info = plistlib.loads(z.read(roots[0]))
        for key, expected in [
            ("CFBundleDisplayName", expected_name),
            ("CFBundleIdentifier", expected_id),
            ("CFBundleVersion", str(expected_build)),
        ]:
            if str(info.get(key)) != expected:
                raise ValueError(f"{key}: expected {expected!r}, got {info.get(key)!r}")
        folder = pathlib.PurePosixPath(roots[0]).parent
        exe = str(folder / info.get("CFBundleExecutable", ""))
        if exe not in files or z.getinfo(exe).file_size == 0:
            raise ValueError("Missing app executable")
        for entry in sorted(files):
            if entry.startswith(str(folder) + "/") and re.search(r"\.(appex|app)/Info\.plist$", entry):
                ext = plistlib.loads(z.read(entry))
                prefix = ext.get("CFBundleIdentifier", "")
                if not (prefix == expected_id or prefix.startswith(expected_id + ".")):
                    raise ValueError("Unexpected app or extension identity: " + entry)
        bad = z.testzip()
        if bad:
            raise ValueError("Corrupt archive entry: " + bad)
        print(f"Verified recovery IPA: {expected_name}, {expected_id}, build {expected_build}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ipa")
    parser.add_argument("name")
    parser.add_argument("bundle")
    parser.add_argument("build")
    args = parser.parse_args()
    verify(args.ipa, args.name, args.bundle, args.build)
