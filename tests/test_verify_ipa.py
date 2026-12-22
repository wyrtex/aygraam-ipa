import contextlib
import io
import pathlib
import plistlib
import sys
import tempfile
import unittest
import zipfile
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
from verify_ipa import verify_ipa

class VerifyIPATest(unittest.TestCase):
    def create_ipa(self, path, name="AyGraam", bundle="net.aygraam.ios", number="100004", executable=True, diagnostics=True, scene=True):
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("Payload/Telegram.app/Info.plist", plistlib.dumps({
                "CFBundleDisplayName": name,
                "CFBundleIdentifier": bundle,
                "CFBundleVersion": number,
                "CFBundleExecutable": "Telegram",
                "UIFileSharingEnabled": diagnostics,
                "LSSupportsOpeningDocumentsInPlace": diagnostics,
                "UIApplicationSceneManifest": {
                    "UISceneConfigurations": {
                        "UIWindowSceneSessionRoleApplication": [
                            {"UISceneDelegateClassName": "SceneDelegate" if scene else "Wrong"}
                        ]
                    }
                },
            }))
            if executable:
                archive.writestr("Payload/Telegram.app/Telegram", b"test fixture")
    def test_valid(self):
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "test.ipa"
            self.create_ipa(path)
            self.assertEqual(verify_ipa(path, "net.aygraam.ios"), "100004")
    def test_native_packaging_signature_metadata(self):
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "test.ipa"
            self.create_ipa(path)
            with self.assertRaisesRegex(ValueError, "Missing upstream build-only signing metadata"):
                verify_ipa(path, "net.aygraam.ios", True)
            with zipfile.ZipFile(path, "a") as archive:
                archive.writestr("Payload/Telegram.app/embedded.mobileprovision", b"test fixture")
                archive.writestr("Payload/Telegram.app/_CodeSignature/CodeResources", b"test fixture")
            self.assertEqual(verify_ipa(path, "net.aygraam.ios", True), "100004")
            with zipfile.ZipFile(path, "a") as archive:
                archive.writestr("Payload/Telegram.app/PlugIns/Share.appex/Info.plist",
                                 plistlib.dumps({"CFBundleIdentifier": "ph.telegra.Telegraph.Share"}))
            with self.assertRaisesRegex(ValueError, "Unexpected embedded app identity"):
                verify_ipa(path, "net.aygraam.ios", True)
    def test_invalid_metadata(self):
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "test.ipa"
            for change, expected in [
                ({"name": "Telegram"}, "Incorrect display name"),
                ({"bundle": "wrong.id"}, "Incorrect bundle ID"),
                ({"number": "abc"}, "Build must be numeric"),
                ({"executable": False}, "Missing or empty app executable"),
                ({"diagnostics": False}, "Startup diagnostic log"),
                ({"scene": False}, "Missing main UIKit SceneDelegate"),
            ]:
                self.create_ipa(path, **change)
                with self.assertRaisesRegex(ValueError, expected):
                    verify_ipa(path, "net.aygraam.ios")

