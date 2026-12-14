import os
import unittest

from helpers import TempCase, records
import paths


class ReadBranchNotes(TempCase):
    def write_notes(self, text):
        path = paths.notes(self.tmp)
        os.makedirs(os.path.dirname(path))
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def test_is_none_without_notes(self):
        self.assertIsNone(records.read_branch_notes(self.tmp))
        self.assertIsNone(records.branch_notes(self.tmp))

    def test_splits_the_text_above_the_first_section_from_the_sections(self):
        self.write_notes("# Branch notes\n\nRole: author\n\n## Purpose\n\nBuild it.\n\n## Guidance\n\n### Rule\n")
        notes = records.read_branch_notes(self.tmp)
        self.assertEqual(notes.preamble, "# Branch notes\n\nRole: author")
        self.assertEqual(notes.sections, {"Purpose": "Build it.", "Guidance": "### Rule"})

    def test_branch_notes_returns_only_the_purpose(self):
        self.write_notes("# Branch notes\n\n## Purpose\n\nBuild it.\n")
        self.assertEqual(records.branch_notes(self.tmp), "Build it.")

    def test_branch_notes_is_empty_without_a_purpose(self):
        self.write_notes("# Branch notes\n\n## Guidance\n\nx\n")
        self.assertEqual(records.branch_notes(self.tmp), "")


if __name__ == "__main__":
    unittest.main()
