import argparse
import json
import os
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[1]
START = "    private func maybeCheckForUpdates() {"
END = "    override var next: UIResponder? {"

def replace_updater(source, method):
    if source.count(START) != 1 or source.count(END) != 1:
        raise ValueError("Upstream updater changed; review before building")
    start, end = source.index(START), source.index(END)
    if end <= start or "self.currentCheckForUpdatesDisposable" not in source[start:end]:
        raise ValueError("Unexpected updater implementation")
    return source[:start] + method.rstrip() + "\n\n" + source[end:]

def patch_unsigned_build(source):
    """Build a device IPA without a distribution signature. ESign signs it later."""
    start = "def build(bazel, arguments):"
    end = "    bazel_command_line.invoke_build()"
    if source.count(start) != 1:
        raise ValueError("Upstream build entry point changed")
    index = source.index(start)
    tail = source[index:]
    if end not in tail:
        raise ValueError("Upstream Bazel invocation changed")
    # Use the upstream provisioning-profile flag and rules_apple sign-later mode.
    replacement = (
        "    bazel_command_line.set_disable_provisioning_profiles()\n"
        "    bazel_command_line.common_build_args.append('--features=disable_legacy_signing')\n"
        "    bazel_command_line.common_build_args.append('--repository_cache=' + os.path.expanduser('~/aygraam-repository-cache'))\n"
        "    bazel_command_line.common_build_args.extend(['--experimental_disk_cache_gc_max_size=5G', '--experimental_disk_cache_gc_idle_delay=10s'])\n"
        + end
    )
    return source[:index] + tail.replace(end, replacement, 1)

def patch_unsigned_profile_partial(source):
    """Omit embedded.mobileprovision from the unsigned artifact only.

    This local build patch does not sign the application or change iOS validation.
    ESign must supply the real profile and signature when installing it.
    """
    start = "    if not profile_artifact:\n"
    end = "    # Create intermediate file with proper name for the binary."
    error = "Building for device, but no provisioning_profile attribute was set."
    if source.count(start) != 1 or source.count(end) != 1:
        raise ValueError("Upstream provisioning profile rule changed; review before building")
    first, last = source.index(start), source.index(end)
    if first >= last or error not in source[first:last] or "fail(" not in source[first:last]:
        raise ValueError("Unexpected missing-profile handling")
    return (source[:first] + start
            + "        # AyGraam sign-later build: the installer embeds the real profile.\n"
            + "        return struct(bundle_files = [])\n\n"
            + source[last:])

def patch_generated_display_name(source):
    # Telegram's Bazel ios_application consumes TelegramInfoPlist, not the legacy Info.plist.
    pattern = r'(?ms)^plist_fragment\(\s*\n\s*name = "TelegramInfoPlist",.*?^\)'
    matches = list(re.finditer(pattern, source))
    if len(matches) != 1:
        raise ValueError("Cannot find exactly one TelegramInfoPlist fragment")
    match = matches[0]
    fragment = match.group()
    original = r'(<key>CFBundleDisplayName</key>\s*<string>)Telegram(</string>)'
    renamed, count = re.subn(original, r'\g<1>AyGraam\g<2>', fragment)
    if count != 1:
        raise ValueError("Generated display name changed; review before building")
    return source[:match.start()] + renamed + source[match.end():]


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError("Upstream startup code changed; review standalone patch")
    return source.replace(old, new, 1)

def patch_standalone_passcode(source):
    """Keep the normal passcode store, using the real signing team's private group if needed."""
    source = replace_once(source, "    public let keychainScope: String?\n", "    public let keychainScope: String?\n    public let privateStorageAccessGroup: String?\n")
    source = replace_once(source, "keychainScope: String? = nil) {", "keychainScope: String? = nil, privateStorageAccessGroup: String? = nil) {")
    source = replace_once(source, "        self.keychainScope = keychainScope\n", "        self.keychainScope = keychainScope\n        self.privateStorageAccessGroup = privateStorageAccessGroup\n")
    anchor = "        if let current = self.configuration {\n"
    source = replace_once(source, anchor, """        if let group = configuration.privateStorageAccessGroup {
            guard configuration.processRole == .mainApp,
                  !group.hasPrefix("group."),
                  group.hasSuffix("." + configuration.appGroupIdentifier.dropFirst("group.".count)),
                  privateAccessGroup?() == group else {
                throw PasscodeError.unavailable
            }
        }
""" + anchor)
    return replace_once(source, "        return configuration.appGroupIdentifier\n", "        return configuration.privateStorageAccessGroup ?? configuration.appGroupIdentifier\n")

def patch_standalone_launch(source):
    old = """        try! PasscodeEnvironment.shared.configure(PasscodeConfiguration(appGroupIdentifier: appGroupName, processRole: .mainApp, biometricKeychainService: walletBiometricKeychainService), privateAccessGroup: {
            BuildConfig.keychainAccessGroup(baseAppBundleId: baseAppBundleId)
        })
        let maybeAppGroupUrl = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: appGroupName)"""
    new = """        var maybeAppGroupUrl = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: appGroupName)
        var standaloneAccessGroup: String?
        if maybeAppGroupUrl == nil {
            NSLog("AyGraam startup: App Group missing; using private app storage")
            if let group = BuildConfig.keychainAccessGroup(baseAppBundleId: baseAppBundleId),
               let support = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first {
                let directory = support.appendingPathComponent("AyGraamStandalone", isDirectory: true)
                do {
                    try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true, attributes: nil)
                    standaloneAccessGroup = group
                    maybeAppGroupUrl = directory
                } catch {
                    NSLog("AyGraam startup: cannot create private storage")
                }
            }
        }
        if maybeAppGroupUrl != nil {
            do {
                try PasscodeEnvironment.shared.configure(PasscodeConfiguration(appGroupIdentifier: appGroupName, processRole: .mainApp, biometricKeychainService: walletBiometricKeychainService, privateStorageAccessGroup: standaloneAccessGroup), privateAccessGroup: {
                    BuildConfig.keychainAccessGroup(baseAppBundleId: baseAppBundleId)
                })
            } catch {
                NSLog("AyGraam startup: passcode configuration failed")
                maybeAppGroupUrl = nil
            }
        }"""
    source = replace_once(source, old, new)
    source = replace_once(source, "        configuration.sharedContainerIdentifier = appGroupName\n", """        if FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: appGroupName) != nil {
            configuration.sharedContainerIdentifier = appGroupName
        }
""")
    source = replace_once(source, "    private var pendingUrlSessionBackgroundEventsCompletion:", "    private var aygraamStartupError: String?\n\n    private var pendingUrlSessionBackgroundEventsCompletion:")
    source = replace_once(source, '            self.mainWindow?.presentNative(UIAlertController(title: nil, message: "Error 2", preferredStyle: .alert))', '            self.aygraamStartupError = "Could not open app storage or Keychain. Check the ESign signature and reinstall without changing the bundle ID. (AG-02)"\n            NSLog("AyGraam startup: AG-02")')
    source = replace_once(source, "        self.window?.makeKeyAndVisible()\n", """        self.window?.makeKeyAndVisible()
        if let message = self.aygraamStartupError {
            let alert = UIAlertController(title: "AyGraam", message: message, preferredStyle: .alert)
            alert.addAction(UIAlertAction(title: "OK", style: .default, handler: nil))
            self.window?.rootViewController?.present(alert, animated: true)
            return
        }
""")
    return source

def patch_tree(root, unsigned=False):
    path = root / "submodules/TelegramUI/Sources/AppDelegate.swift"
    method = (ROOT / "patches/update-method.swift").read_text()
    source = replace_updater(path.read_text(), method)
    if unsigned:
        source = patch_standalone_launch(source)
        passcode = root / "submodules/PasscodeCore/Sources/Passcode.swift"
        passcode.write_text(patch_standalone_passcode(passcode.read_text()))
    path.write_text(source)
    plist = root / "Telegram/Telegram-iOS/Info.plist"
    text = plist.read_text()
    old = "<string>${APP_NAME}</string>"
    if text.count(old) != 1:
        raise ValueError("Upstream display name changed")
    plist.write_text(text.replace(old, "<string>AyGraam</string>", 1))
    bazel_build = root / "Telegram/BUILD"
    bazel_build.write_text(patch_generated_display_name(bazel_build.read_text()))
    if unsigned:
        make = root / "build-system/Make/Make.py"
        make.write_text(patch_unsigned_build(make.read_text()))
        profile_rule = root / "build-system/bazel-rules/rules_apple/apple/internal/partials/provisioning_profile.bzl"
        profile_rule.write_text(patch_unsigned_profile_partial(profile_rule.read_text()))

def config(root, output):
    template = root / "build-system/template_minimal_development_configuration.json"
    data = json.loads(template.read_text())
    api_id, api_hash = [os.environ.get(k, "") for k in ("TG_API_ID", "TG_API_HASH")]
    # A local unsigned build does not have a signing team. ESign replaces the signature.
    team = os.environ.get("AYGRAAM_TEAM_ID") or "0000000000"
    bundle = os.environ.get("AYGRAAM_BUNDLE_ID") or "net.aygraam.ios"
    if not api_id.isdigit() or int(api_id) <= 0 or not re.fullmatch(r"[a-fA-F0-9]{32}", api_hash) or not re.fullmatch(r"[A-Z0-9]{10}", team):
        raise ValueError("Configure TG_API_ID and TG_API_HASH in Actions secrets; check optional AYGRAAM_TEAM_ID")
    if not re.fullmatch(r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+", bundle):
        raise ValueError("Invalid bundle identifier")
    data.update(bundle_id=bundle, api_id=api_id, api_hash=api_hash, team_id=team,
                app_specific_url_scheme="aygraam", is_internal_build="false",
                is_appstore_build="false", enable_siri=False, enable_icloud=False)
    output.write_text(json.dumps(data, indent=2))
    output.chmod(0o600)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("upstream", type=pathlib.Path)
    parser.add_argument("--config", type=pathlib.Path)
    parser.add_argument("--unsigned", action="store_true")
    args = parser.parse_args()
    patch_tree(args.upstream, unsigned=args.unsigned)
    if args.config:
        config(args.upstream, args.config)
