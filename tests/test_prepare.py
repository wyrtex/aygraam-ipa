import pathlib, sys, unittest
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "scripts"))
from prepare import replace_updater, START, END

class PatchTest(unittest.TestCase):
    def test_replacement(self):
        src = "prefix\n" + START + "\n self.currentCheckForUpdatesDisposable\n }\n" + END + "\n suffix"
        self.assertEqual(replace_updater(src, "new"), "prefix\nnew\n\n" + END + "\n suffix")
    def test_fail_closed(self):
        for src in ("", START + END, END + START, START + START + END):
            with self.assertRaises(ValueError):
                replace_updater(src, "new")

if __name__ == "__main__":
    unittest.main()
