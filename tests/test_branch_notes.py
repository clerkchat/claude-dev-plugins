import os
import unittest

from helpers import branch_notes as notes_text
from helpers import TempCase, count_git_runs, init_repo, run_ok, run_script, write_file
import branch_notes
import paths

NOTES = "# Branch notes\n\n## Purpose\n\nBuild it.\n"
AUTHOR_NOTES = "# Branch notes\n\nRole: author\n\n## Purpose\n\nBuild it.\n"


def stacked_notes(branch="feat/a"):
    return notes_text(role="author", purpose="\nBuild it.", base=branch)


class BranchNotesCase(TempCase):
    def setUp(self):
        super().setUp()
        self.worktree = self.tmp

    def write_notes(self, text):
        write_file(paths.notes(self.worktree), text)

    def notes(self):
        with open(paths.notes(self.worktree), encoding="utf-8") as f:
            return f.read()


class ReadBranchNotes(BranchNotesCase):
    def test_is_none_without_notes(self):
        self.assertIsNone(branch_notes.read_branch_notes(self.tmp))
        self.assertIsNone(branch_notes.branch_purpose(self.tmp))

    def test_splits_the_text_above_the_first_section_from_the_sections(self):
        self.write_notes("# Branch notes\n\nRole: author\n\n## Purpose\n\nBuild it.\n\n## Guidance\n\n### Rule\n")
        notes = branch_notes.read_branch_notes(self.tmp)
        self.assertEqual(notes.preamble, "# Branch notes\n\nRole: author")
        self.assertEqual(notes.sections, {"Purpose": "Build it.", "Guidance": "### Rule"})

    def test_branch_purpose_returns_only_the_purpose(self):
        self.write_notes("# Branch notes\n\n## Purpose\n\nBuild it.\n")
        self.assertEqual(branch_notes.branch_purpose(self.tmp), "Build it.")

    def test_branch_purpose_is_empty_without_a_purpose(self):
        self.write_notes("# Branch notes\n\n## Guidance\n\nx\n")
        self.assertEqual(branch_notes.branch_purpose(self.tmp), "")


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


class StackedCase(BranchNotesCase):
    """feat/b, checked out, is cut from feat/a, which has a commit origin/main lacks."""

    def setUp(self):
        super().setUp()
        self.repo = init_repo(self.path("wt"))
        self.worktree = self.repo.path
        self.repo.git("checkout", "-q", "-b", "feat/a")
        self.repo.commit("a one")
        self.repo.git("checkout", "-q", "-b", "feat/b")
        self.repo.commit("b one")

    def sha(self, ref):
        return self.repo.git("rev-parse", ref)

    def base(self):
        found = branch_notes.resolve_base(self.worktree)
        return found.ref, branch_notes.stacked_on_text(found)

    def print_base(self, *extra):
        return run_ok("records", "base", self.worktree, *extra)

    def drop_origin(self):
        self.repo.git("remote", "remove", "origin")


class BaseTests(StackedCase):
    def test_is_the_remote_main_without_a_base_line(self):
        self.write_notes(AUTHOR_NOTES)
        self.assertEqual(self.base(), ("origin/main", "none"))

    def test_is_empty_without_a_base_line_or_a_remote_main(self):
        self.drop_origin()
        self.assertEqual(self.base(), ("", "none"))

    def test_is_the_local_base_branch_while_it_holds_commits_the_remote_main_lacks(self):
        self.write_notes(stacked_notes())
        self.assertEqual(self.base(), ("feat/a", "feat/a"))

    def test_is_the_origin_base_branch_when_there_is_no_local_one(self):
        self.repo.git("push", "-q", "origin", "feat/a")
        self.repo.git("branch", "-q", "-D", "feat/a")
        self.write_notes(stacked_notes())
        self.assertEqual(self.base(), ("origin/feat/a", "feat/a"))

    def test_lapses_when_the_remote_main_contains_the_base_branch(self):
        self.repo.git("push", "-q", "origin", "feat/a:main")
        self.write_notes(stacked_notes())
        self.assertEqual(self.base(), ("origin/main", "none (the Base line names feat/a, which is contained in origin/main)"))

    def test_lapses_when_the_base_branch_is_gone(self):
        self.write_notes(stacked_notes("feat/gone"))
        self.assertEqual(self.base(), ("origin/main", "none (the Base line names feat/gone, which no longer exists here or on origin)"))

    def test_is_the_base_branch_when_there_is_no_remote_main(self):
        self.drop_origin()
        self.write_notes(stacked_notes())
        self.assertEqual(self.base(), ("feat/a", "feat/a"))

    def test_ignores_a_base_line_inside_a_section(self):
        self.write_notes("# Branch notes\n\n## Purpose\n\nBase: feat/a\n")
        self.assertEqual(self.base(), ("origin/main", "none"))

    def test_reads_a_branch_named_disagree_as_a_branch(self):
        self.write_notes(stacked_notes("disagree"))
        self.assertEqual(self.base(), ("origin/main", "none (the Base line names disagree, which no longer exists here or on origin)"))

    def test_names_a_base_line_that_names_no_branch(self):
        self.write_notes("# Branch notes\n\nBase:\n")
        self.assertEqual(run_script("records", "base", self.worktree), (1, "the branch notes' line `Base:` names no branch"))

    def test_names_the_base_lines_that_disagree(self):
        self.write_notes("# Branch notes\n\nBase: feat/a\nBase: feat/A\n")
        self.assertEqual(run_script("records", "base", self.worktree), (1, "the branch notes' Base lines disagree: `Base: feat/a` and `Base: feat/A`"))


class BranchBaseTests(StackedCase):
    def test_runs_two_git_commands_when_the_notes_have_no_base_line(self):
        self.write_notes(AUTHOR_NOTES)
        spawn_git = count_git_runs(self)
        branch_notes.branch_base(self.worktree)
        self.assertEqual(spawn_git.call_count, 2)


class WhenTheBaseBranchIsSquashMergedTests(StackedCase):
    """feat/a lands on origin/main as one squashed commit and is kept."""

    def setUp(self):
        super().setUp()
        self.repo.squash_merge("feat/a")
        self.repo.git("checkout", "-q", "feat/b")
        self.write_notes(stacked_notes())

    def rebase_away(self):
        self.repo.git("rebase", "-q", "--onto", "origin/main", "feat/a")

    def test_is_the_base_branchs_tip_while_a_squash_merged_base_is_not_yet_rebased_away(self):
        self.assertEqual(branch_notes.branch_base(self.worktree), self.sha("feat/a"))

    def test_stays_stacked_while_the_base_is_not_yet_rebased_away(self):
        self.assertEqual(self.base(), ("feat/a", "feat/a"))

    def test_is_the_merge_base_with_the_remote_main_once_a_squash_merged_base_is_rebased_away(self):
        self.rebase_away()
        self.assertEqual(branch_notes.branch_base(self.worktree), self.sha("origin/main"))

    def test_prints_the_base_line_as_lapsed_beside_main_once_it_is_rebased_away(self):
        self.rebase_away()
        self.assertEqual(
            self.print_base(),
            f"ref: origin/main\ncommit: {self.sha('origin/main')}\n"
            "stacked on: none (the Base line names feat/a, which meets this branch behind its merge base with origin/main)",
        )


class PrintBaseTests(StackedCase):
    def test_prints_the_remote_main_and_no_branch_without_a_base_line(self):
        self.assertEqual(self.print_base(), f"ref: origin/main\ncommit: {self.sha('main')}\nstacked on: none")

    def test_prints_the_base_branch_and_its_merge_base_when_stacked(self):
        self.write_notes(stacked_notes())
        self.assertEqual(self.print_base(), f"ref: feat/a\ncommit: {self.sha('feat/a')}\nstacked on: feat/a")

    def test_prints_why_a_lapsed_base_line_no_longer_holds(self):
        self.repo.git("push", "-q", "origin", "feat/a:main")
        self.write_notes(stacked_notes())
        self.assertEqual(
            self.print_base(),
            f"ref: origin/main\ncommit: {self.sha('feat/a')}\nstacked on: none (the Base line names feat/a, which is contained in origin/main)",
        )

    def test_prints_none_for_each_value_without_a_base_ref(self):
        self.drop_origin()
        self.assertEqual(self.print_base(), "ref: none\ncommit: none\nstacked on: none")


class SetBaseTests(StackedCase):
    def refusal(self, branch):
        return run_script("records", "base", self.worktree, "--set", branch)

    def test_puts_the_line_under_the_role_line(self):
        self.write_notes(AUTHOR_NOTES)
        self.print_base("--set", "feat/a")
        self.assertEqual(self.notes(), stacked_notes())

    def test_puts_the_line_under_the_title_without_a_role_line(self):
        self.write_notes(NOTES)
        self.print_base("--set", "feat/a")
        self.assertEqual(self.notes(), "# Branch notes\n\nBase: feat/a\n\n## Purpose\n\nBuild it.\n")

    def test_leaves_one_line_when_there_were_two(self):
        self.write_notes("# Branch notes\n\nRole: author\nBase: feat/x\nBase: feat/y\n\n## Purpose\n\nBuild it.\n")
        self.print_base("--set", "feat/a")
        self.assertEqual(self.notes(), stacked_notes())

    def test_prints_the_base_it_set(self):
        self.assertEqual(self.print_base("--set", "feat/a"), f"ref: feat/a\ncommit: {self.sha('feat/a')}\nstacked on: feat/a")

    def test_strips_a_leading_origin_from_the_branch(self):
        self.print_base("--set", "origin/feat/a")
        self.assertEqual(self.notes(), "# Branch notes\n\nBase: feat/a\n")

    def test_refuses_origin_main_as_the_main_branch(self):
        self.assertEqual(self.refusal("origin/main"), (1, "not setting the Base line to main: it is the main branch, which needs no Base line"))

    def test_refuses_a_branch_neither_local_nor_on_origin(self):
        self.assertEqual(self.refusal("feat/gone"), (1, "not setting the Base line to feat/gone: it exists neither locally nor on origin"))

    def test_refuses_the_worktrees_own_branch(self):
        self.assertEqual(self.refusal("feat/b"), (1, "not setting the Base line to feat/b: it is this worktree's own branch"))

    def test_refuses_the_main_branch(self):
        self.assertEqual(self.refusal("main"), (1, "not setting the Base line to main: it is the main branch, which needs no Base line"))

    def test_a_refusal_leaves_the_notes(self):
        self.write_notes(AUTHOR_NOTES)
        self.refusal("main")
        self.assertEqual(self.notes(), AUTHOR_NOTES)


class ClearBaseTests(StackedCase):
    def test_removes_the_line(self):
        self.write_notes(stacked_notes())
        self.print_base("--clear")
        self.assertEqual(self.notes(), AUTHOR_NOTES)

    def test_prints_the_remote_main(self):
        self.write_notes(stacked_notes())
        self.assertEqual(self.print_base("--clear"), f"ref: origin/main\ncommit: {self.sha('main')}\nstacked on: none")

    def test_writes_no_notes_when_there_are_none(self):
        self.print_base("--clear")
        self.assertFalse(os.path.exists(paths.notes(self.worktree)))


if __name__ == "__main__":
    unittest.main()
