import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import workday_profile as profiles
from workday import layout


class WorkdayProfileTest(unittest.TestCase):
    def test_editor_and_concurrent_save(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "workday.json"
            records = "1\t1\t2\n1\t2\tLocal work\t~/My Project\n1\t1\tRemote\tdevbox\n"
            revision = profiles.editor_save(path, "new\t1\n" + records)
            expected = revision + "\t1\n" + records
            self.assertEqual("\n".join(profiles.editor_read(path)) + "\n", expected)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            profiles.editor_save(path, revision + "\t0\n")
            with self.assertRaisesRegex(ValueError, "changed elsewhere"):
                profiles.editor_save(path, expected)
            self.assertEqual(list(profiles.editor_read(path, True))[1:], records.splitlines())
            self.assertEqual(profiles.parse(path.read_bytes())["tags"], {})

    def test_validation(self):
        for record in ("1\t1\tA\t-o", "1\t0\tB\trelative",
                       "1\t0\tA\t~\n1\t0\tA\t~", "1\t1\tA\tuser;cmd"):
            with self.assertRaises(ValueError):
                profiles.editor_save(None, "new\t0\n1\t1\t0\n" + record)
        with self.assertRaises(ValueError):
            profiles.parse('{"tags": {}, "tags": {}}')

    def test_splits(self):
        for shape in profiles.SHAPES:
            for n in range(2, 10):
                tree = layout(list("abcdefghi"[:n]), shape)["layout"]
                self.assertEqual(tree["vertical"], shape in ("rows", "stack"))
                self.assertEqual(len(tree["Desk"]), n if shape in ("columns", "stack") else 2)
                self.assertEqual(str(tree).count("--pane="), n)


if __name__ == "__main__":
    unittest.main()
