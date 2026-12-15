import unittest

from helpers import TempCase, records, run_ok, run_script, write_file
import paths

NOTES = "# Branch notes\n\n## Purpose\n\nBuild it.\n"


class BranchNotesCase(TempCase):
    def write_notes(self, text):
        write_file(paths.notes(self.tmp), text)

    def notes(self):
        with open(paths.notes(self.tmp), encoding="utf-8") as f:
            return f.read()


class ReadBranchNotes(BranchNotesCase):
    def test_is_none_without_notes(self):
        self.assertIsNone(records.read_branch_notes(self.tmp))
        self.assertIsNone(records.branch_purpose(self.tmp))

    def test_splits_the_text_above_the_first_section_from_the_sections(self):
        self.write_notes("# Branch notes\n\nRole: author\n\n## Purpose\n\nBuild it.\n\n## Guidance\n\n### Rule\n")
        notes = records.read_branch_notes(self.tmp)
        self.assertEqual(notes.preamble, "# Branch notes\n\nRole: author")
        self.assertEqual(notes.sections, {"Purpose": "Build it.", "Guidance": "### Rule"})

    def test_branch_purpose_returns_only_the_purpose(self):
        self.write_notes("# Branch notes\n\n## Purpose\n\nBuild it.\n")
        self.assertEqual(records.branch_purpose(self.tmp), "Build it.")

    def test_branch_purpose_is_empty_without_a_purpose(self):
        self.write_notes("# Branch notes\n\n## Guidance\n\nx\n")
        self.assertEqual(records.branch_purpose(self.tmp), "")


class ReadRole(BranchNotesCase):
    def role(self):
        return run_ok("records", "role", self.tmp)

    def test_is_unset_without_notes(self):
        self.assertEqual(self.role(), "unset")

    def test_is_unset_without_a_role_line(self):
        self.write_notes(NOTES)
        self.assertEqual(self.role(), "unset")

    def test_reads_the_line_under_the_title(self):
        self.write_notes("# Branch notes\n\nRole: reviewer\n\n## Purpose\n\nBuild it.\n")
        self.assertEqual(self.role(), "reviewer")

    def test_ignores_a_role_line_inside_a_section(self):
        self.write_notes("# Branch notes\n\n## Purpose\n\nRole: reviewer\n")
        self.assertEqual(self.role(), "unset")

    def test_ignores_trailing_spaces(self):
        self.write_notes("# Branch notes\n\nRole: reviewer  \n")
        self.assertEqual(self.role(), "reviewer")

    def test_ignores_the_case_of_the_line(self):
        self.write_notes("# Branch notes\n\nrole: Reviewer\n")
        self.assertEqual(self.role(), "reviewer")

    def test_reads_a_line_in_markdown_form(self):
        for line in ("- Role: reviewer", "  Role: reviewer", "* **Role:** reviewer", "**Role**: reviewer"):
            with self.subTest(line=line):
                self.write_notes(f"# Branch notes\n\n{line}\n")
                self.assertEqual(self.role(), "reviewer")

    def test_ignores_a_word_starting_with_role(self):
        self.write_notes("# Branch notes\n\nRoles are open.\n")
        self.assertEqual(self.role(), "unset")

    def test_names_the_line_as_written_when_it_names_another_role(self):
        self.write_notes("# Branch notes\n\n- ROLE: Maintainer\n")
        self.assertEqual(run_script("records", "role", self.tmp), (1, "the branch notes' line `- ROLE: Maintainer` names neither author nor reviewer"))

    def test_reads_repeated_lines_that_agree(self):
        self.write_notes("# Branch notes\n\nRole: reviewer\nrole: Reviewer\n")
        self.assertEqual(self.role(), "reviewer")

    def test_names_the_lines_that_disagree(self):
        self.write_notes("# Branch notes\n\nRole: author\nRole: reviewer\n")
        self.assertEqual(run_script("records", "role", self.tmp), (1, "the branch notes' Role lines disagree: `Role: author` and `Role: reviewer`"))


class SetRole(BranchNotesCase):
    def set_role(self, value="author"):
        return run_ok("records", "role", self.tmp, "--set", value)

    def test_prints_the_role_it_set(self):
        self.write_notes(NOTES)
        self.assertEqual(self.set_role("reviewer"), "reviewer")

    def test_inserts_the_line_under_the_title_above_purpose(self):
        self.write_notes(NOTES)
        self.set_role()
        self.assertEqual(self.notes(), "# Branch notes\n\nRole: author\n\n## Purpose\n\nBuild it.\n")

    def test_replaces_an_existing_line_and_nothing_else(self):
        self.write_notes("# Branch notes\n\nRole: author\nKept.\n\n## Purpose\n\nBuild it.\n")
        self.set_role("reviewer")
        self.assertEqual(self.notes(), "# Branch notes\n\nRole: reviewer\nKept.\n\n## Purpose\n\nBuild it.\n")

    def test_leaves_one_line_when_there_were_two(self):
        self.write_notes("# Branch notes\n\nRole: author\nKept.\nrole: Reviewer \n\n## Purpose\n\nBuild it.\n")
        self.set_role("reviewer")
        self.assertEqual(self.notes(), "# Branch notes\n\nRole: reviewer\nKept.\n\n## Purpose\n\nBuild it.\n")

    def test_replaces_a_line_in_another_case_with_trailing_spaces(self):
        self.write_notes("# Branch notes\n\nROLE: Author  \n\n## Purpose\n\nBuild it.\n")
        self.set_role("reviewer")
        self.assertEqual(self.notes(), "# Branch notes\n\nRole: reviewer\n\n## Purpose\n\nBuild it.\n")

    def test_replaces_a_line_in_markdown_form_instead_of_adding_one(self):
        self.write_notes("# Branch notes\n\n- **Role:** reviewer\n\n## Purpose\n\nBuild it.\n")
        self.set_role()
        self.assertEqual(self.notes(), "# Branch notes\n\nRole: author\n\n## Purpose\n\nBuild it.\n")

    def test_leaves_a_line_below_purpose_alone_and_inserts_one_above(self):
        self.write_notes("# Branch notes\n\n## Purpose\n\nRole: reviewer\n")
        self.set_role()
        self.assertEqual(self.notes(), "# Branch notes\n\nRole: author\n\n## Purpose\n\nRole: reviewer\n")

    def test_replaces_a_line_naming_another_role(self):
        self.write_notes("# Branch notes\n\nRole: maintainer\n")
        self.assertEqual(self.set_role(), "author")

    def test_refuses_a_value_that_is_no_role_and_leaves_the_notes(self):
        self.write_notes(NOTES)
        code, _ = run_script("records", "role", self.tmp, "--set", "maintainer")
        self.assertNotEqual(code, 0)
        self.assertEqual(self.notes(), NOTES)

    def test_writes_titled_notes_when_there_are_none(self):
        self.set_role()
        self.assertEqual(self.notes(), "# Branch notes\n\nRole: author\n")

    def test_puts_the_line_first_in_notes_without_a_title(self):
        self.write_notes("## Purpose\n\nBuild it.\n")
        self.set_role()
        self.assertEqual(self.notes(), "Role: author\n\n## Purpose\n\nBuild it.\n")


if __name__ == "__main__":
    unittest.main()
