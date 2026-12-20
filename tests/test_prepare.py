import pathlib, sys, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
from prepare import replace_updater, patch_unsigned_build, patch_unsigned_profile_partial, patch_generated_display_name, START, END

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
    def test_fail_closed(self):
        for src in ("", START + END, END + START, START + START + END):
            with self.assertRaises(ValueError):
                replace_updater(src, "new")

if __name__ == "__main__":
    unittest.main()
