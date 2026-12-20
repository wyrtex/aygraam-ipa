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
    def create_ipa(self, path, name="AyGraam", bundle="net.aygraam.ios", number="100004", executable=True):
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("Payload/Telegram.app/Info.plist", plistlib.dumps({
                "CFBundleDisplayName": name,
                "CFBundleIdentifier": bundle,
                "CFBundleVersion": number,
                "CFBundleExecutable": "Telegram",
            }))
            if executable:
                archive.writestr("Payload/Telegram.app/Telegram", b"test fixture")
    def test_valid(self):
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "test.ipa"
            self.create_ipa(path)
            self.assertEqual(verify_ipa(path, "net.aygraam.ios"), "100004")
    def test_invalid_metadata(self):
        with tempfile.TemporaryDirectory() as d:
            path = pathlib.Path(d) / "test.ipa"
            for change, expected in [
                ({"name": "Telegram"}, "Incorrect display name"),
                ({"bundle": "wrong.id"}, "Incorrect bundle ID"),
                ({"number": "abc"}, "Build must be numeric"),
                ({"executable": False}, "Missing or empty app executable"),
            ]:
                self.create_ipa(path, **change)
                with self.assertRaisesRegex(ValueError, expected):
                    verify_ipa(path, "net.aygraam.ios")
