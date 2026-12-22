import datetime
import pathlib
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
from packaging_profiles import prepare_fixture


class PackagingFixtureTest(unittest.TestCase):
    def setUp(self):
        self.now = datetime.datetime(2026, 12, 22)
        self.profile = {
            "TeamIdentifier": ["TESTTEAM00"],
            "DeveloperCertificates": [b"dummy certificate"],
            "Entitlements": {
                "application-identifier": "TESTTEAM00.ph.telegra.Telegraph.Share",
                "com.apple.security.application-groups": ["group.ph.telegra.Telegraph"],
                "keychain-access-groups": ["TESTTEAM00.*"],
            },
        }

    @patch("packaging_profiles.openssl", return_value=b"subject=CN=Fixture,OU=SELFSIGNED")
    def test_fixture_uses_independent_bundle(self, mock):
        output = prepare_fixture(self.profile, "TESTTEAM00", "net.aygraam.ios", self.now)
        self.assertEqual(output["Entitlements"]["application-identifier"], "TESTTEAM00.net.aygraam.ios.Share")
        self.assertEqual(output["Entitlements"]["com.apple.security.application-groups"], ["group.net.aygraam.ios"])
        self.assertEqual(output["Entitlements"]["keychain-access-groups"], ["TESTTEAM00.*"])
        self.assertEqual(output["ExpirationDate"], self.now + datetime.timedelta(days=7))
        self.assertIn("ph.telegra.Telegraph", self.profile["Entitlements"]["application-identifier"])

    @patch("packaging_profiles.openssl", return_value=b"subject=CN=Real Apple Distribution")
    def test_refuse_real_profiles(self, mock):
        with self.assertRaisesRegex(ValueError, "not an upstream self-signed fixture"):
            prepare_fixture(self.profile, "TESTTEAM00", "net.aygraam.ios", self.now)
