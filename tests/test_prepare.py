import pathlib, sys, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
from prepare import replace_updater, patch_unsigned_build, patch_unsigned_profile_partial, patch_generated_display_name, patch_standalone_launch, patch_standalone_passcode, patch_diagnostic_plist, patch_startup_scene, mark_before, START, END

class PatchTest(unittest.TestCase):
    def test_replacement(self):
        src = "prefix\n" + START + "\n self.currentCheckForUpdatesDisposable\n }\n" + END + "\n suffix"
        self.assertEqual(replace_updater(src, "new"), "prefix\nnew\n\n" + END + "\n suffix")
    def test_unsigned_build(self):
        src = "def other():\n    bazel_command_line.invoke_build()\n\ndef build(bazel, arguments):\n    bazel_command_line.invoke_build()\n"
        patched = patch_unsigned_build(src)
        self.assertEqual(patched.count("set_disable_provisioning_profiles()"), 1)
        self.assertIn("--features=disable_legacy_signing", patched)
        self.assertTrue(patched.startswith("def other():\n    bazel_command_line.invoke_build()"))
        with self.assertRaises(ValueError):
            patch_unsigned_build("def build(bazel, arguments):\n    pass")
    def test_unsigned_profile_partial(self):
        src = """def _provisioning_profile_partial_impl():
    if not profile_artifact:
        fail("Building for device, but no provisioning_profile attribute was set.")

    # Create intermediate file with proper name for the binary.
    actions.symlink()
"""
        result = patch_unsigned_profile_partial(src)
        self.assertIn("return struct(bundle_files = [])", result)
        self.assertNotIn("fail(", result)
        self.assertIn("actions.symlink()", result)
        with self.assertRaises(ValueError):
            patch_unsigned_profile_partial(src.replace("fail(", "other("))
    def test_generated_name(self):
        src = """plist_fragment(
    name = "AppNameInfoPlist",
    template = """
        src += '"""\n    <key>CFBundleDisplayName</key>\n    <string>Telegram</string>\n    """\n)\n'
        src += 'plist_fragment(\n    name = "TelegramInfoPlist",\n    template = """\n    <key>CFBundleDisplayName</key>\n    <string>Telegram</string>\n    <key>CFBundleName</key>\n    <string>Telegram</string>\n    """\n)\n'
        result = patch_generated_display_name(src)
        self.assertEqual(result.count("<string>AyGraam</string>"), 1)
        self.assertIn('<key>CFBundleDisplayName</key>\n    <string>AyGraam</string>', result)
        self.assertIn('<key>CFBundleName</key>\n    <string>Telegram</string>', result)
        self.assertEqual(result.split('name = "TelegramInfoPlist"')[0], src.split('name = "TelegramInfoPlist"')[0])
        with self.assertRaises(ValueError):
            patch_generated_display_name(src.replace('name = "TelegramInfoPlist"', 'name = "Other"'))
    def test_standalone_passcode_preserves_shared_group(self):
        src = """    public let keychainScope: String?
    public init(keychainScope: String? = nil) {
        self.keychainScope = keychainScope
        if let current = self.configuration {
        return configuration.appGroupIdentifier
"""
        result = patch_standalone_passcode(src)
        self.assertIn("configuration.privateStorageAccessGroup ?? configuration.appGroupIdentifier", result)
        self.assertIn("configuration.processRole == .mainApp", result)
        self.assertIn("privateAccessGroup?() == group", result)
        with self.assertRaises(ValueError):
            patch_standalone_passcode("")
    def test_standalone_launch_requires_actual_keychain_group(self):
        src = """        try! PasscodeEnvironment.shared.configure(PasscodeConfiguration(appGroupIdentifier: appGroupName, processRole: .mainApp, biometricKeychainService: walletBiometricKeychainService), privateAccessGroup: {
            BuildConfig.keychainAccessGroup(baseAppBundleId: baseAppBundleId)
        })
        let maybeAppGroupUrl = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: appGroupName)
        configuration.sharedContainerIdentifier = appGroupName
    private var pendingUrlSessionBackgroundEventsCompletion: (() -> Void)?
            self.mainWindow?.presentNative(UIAlertController(title: nil, message: "Error 2", preferredStyle: .alert))
        self.window?.makeKeyAndVisible()
"""
        result = patch_standalone_launch(src)
        self.assertIn("if maybeAppGroupUrl == nil", result)
        self.assertIn("privateStorageAccessGroup: standaloneAccessGroup", result)
        self.assertIn("BuildConfig.keychainAccessGroup", result)
        self.assertIn("AG-02", result)
        self.assertIn("rootViewController?.present(alert", result)
        with self.assertRaises(ValueError):
            patch_standalone_launch(src.replace("Error 2", "changed"))
    def test_diagnostic_plist(self):
        src = 'plist_fragment(\n    name = "TelegramInfoPlist",\n    <key>UIFileSharingEnabled</key>\n    <false/>\n)\n'
        result = patch_diagnostic_plist(src)
        self.assertIn("<key>UIFileSharingEnabled</key>\n    <true/>", result)
        self.assertIn("<key>LSSupportsOpeningDocumentsInPlace</key>\n    <true/>", result)
        with self.assertRaises(ValueError):
            patch_diagnostic_plist(src.replace("TelegramInfoPlist", "Other"))
    def test_diagnostic_mark_fail_closed(self):
        anchor = "        execute()"
        self.assertEqual(mark_before(anchor, anchor, "A01 test"), '        AyGraamStartupTrace.mark("A01 test")\n' + anchor)
        with self.assertRaises(ValueError):
            mark_before(anchor + anchor, anchor, "A01 test")
    def test_early_log_and_privacy(self):
        root = pathlib.Path(__file__).resolve().parents[1]
        main = (root / "patches/startup-main.m").read_text()
        swift = (root / "patches/startup-diagnostics.swift").read_text()
        self.assertLess(main.index("M00 main entered"), main.index("return UIApplicationMain"))
        self.assertIn("AyGraam-startup-previous.log", main)
        self.assertIn("options: .atomic", swift)
        self.assertIn("static func finish", swift)
        self.assertNotIn("apiHash", swift)
    def test_fail_closed(self):
        for src in ("", START + END, END + START, START + START + END):
            with self.assertRaises(ValueError):
                replace_updater(src, "new")

if __name__ == "__main__":
    unittest.main()

