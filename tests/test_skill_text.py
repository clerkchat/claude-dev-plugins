import glob
import os
import re
import unittest

from helpers import PLUGIN, ROOT


def text_of(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return " ".join(f.read().split())


class ReviewTriageStepFourTest(unittest.TestCase):
    def setUp(self):
        self.text = text_of(PLUGIN, "skills", "review-triage", "SKILL.md")

    def test_runs_render_body_after_writing_the_sentence(self):
        self.assertIn("post-review.py <run> --repo <worktree> --render-body", self.text)

    def test_tells_the_user_the_whole_file_is_theirs_to_edit(self):
        self.assertIn("the whole file is theirs to edit", self.text)


class ReviewSkillTest(unittest.TestCase):
    def setUp(self):
        self.text = text_of(PLUGIN, "skills", "review", "SKILL.md")

    def test_ends_the_plan_with_a_not_run_table(self):
        self.assertIn("## Not run | lens | cause |", self.text)

    def test_writes_the_table_with_no_rows_for_a_pass(self):
        self.assertIn("always empty with `--pass`", self.text)

    def test_lists_the_review_file_as_the_sentence_and_the_rendered_block(self):
        self.assertIn("`review.md` the review body (the drafted sentence, then the range line and the how-reviewed block `--render-body` writes)", self.text)


FLAG_WITH_HASH_ID = re.compile(r"--(?:set|instruct|note|close|keep-open|recheck|posted|update-published|group|ungroup)[ =]#")
DECIMAL_FINDING_NAME = re.compile(r"\bfindings? \d")


class FindingIdWording:
    parts = ()

    def setUp(self):
        self.text = text_of(PLUGIN, *self.parts)

    def test_names_no_finding_by_a_hash_and_id_in_a_flag(self):
        self.assertIsNone(FLAG_WITH_HASH_ID.search(self.text))

    def test_names_no_finding_by_a_number(self):
        self.assertIsNone(DECIMAL_FINDING_NAME.search(self.text))

    def test_has_no_renumber_flag(self):
        self.assertNotIn("--renumber", self.text)


class ReviewSkillFindingIdsTest(FindingIdWording, unittest.TestCase):
    parts = ("skills", "review", "SKILL.md")

    def test_reopens_a_finding_through_set_with_its_finding_id(self):
        self.assertIn("--set <finding>=open", self.text)

    def test_takes_finding_ids_in_close_and_recheck(self):
        self.assertIn("--close <finding>,<finding>", self.text)
        self.assertIn("--recheck <finding>[,<finding>...]", self.text)

    def test_takes_a_finding_id_in_instruct_and_note(self):
        self.assertIn("--instruct <finding>=<choice>[:note]", self.text)
        self.assertIn("--note <finding>=<file>", self.text)


class ReviewTriageSkillFindingIdsTest(FindingIdWording, unittest.TestCase):
    parts = ("skills", "review-triage", "SKILL.md")

    def test_marks_a_finding_fixed_through_set_with_its_finding_id(self):
        self.assertIn("--set <finding>=fixed:<sha>", self.text)

    def test_takes_finding_ids_in_group_and_ungroup(self):
        self.assertIn("--group <lead>:<finding>[,<finding>]", self.text)
        self.assertIn("--ungroup <finding>[,<finding>]", self.text)

    def test_reads_the_drafters_parts_by_finding_id_heading(self):
        self.assertIn("a `## <finding id>: <form>` heading", self.text)

    def test_posts_each_draft_by_finding_id(self):
        self.assertIn("--posted <finding id>=<path>", self.text)


class ReviewFixSkillFindingIdsTest(FindingIdWording, unittest.TestCase):
    parts = ("skills", "review-fix", "SKILL.md")

    def test_takes_finding_ids_as_its_argument(self):
        self.assertIn('argument-hint: "<finding>[,<finding>...] [as recommended', self.text)

    def test_records_a_stop_with_instruct_and_a_finding_id(self):
        self.assertIn("--instruct <finding>=discuss:<reason>", self.text)

    def test_reports_each_outcome_by_finding_id(self):
        self.assertIn("<finding id> fixed in 1a2b3c4", self.text)


class PostDrafterFindingIdsTest(FindingIdWording, unittest.TestCase):
    parts = ("agents", "post-drafter.md")

    def test_heads_a_part_with_the_finding_id_and_its_form(self):
        self.assertIn("A part is a heading `## <finding id>: <form>`", self.text)

    def test_heads_a_part_it_does_not_draft_with_the_finding_id(self):
        self.assertIn("`## <finding id>: not drafted: <why>`", self.text)

    def test_heads_no_part_with_a_number(self):
        self.assertNotIn("## <number>:", self.text)


class DesignCheckFilesTest(unittest.TestCase):
    def setUp(self):
        self.text = text_of(PLUGIN, "skills", "design-check", "SKILL.md")

    def test_names_a_check_after_its_record_and_the_checks_number(self):
        self.assertIn("the first check is `<checks>/BRIEF-4tn8v2c.CHECK-1.md`, with its own files in `<checks>/BRIEF-4tn8v2c.CHECK-1/`", self.text)

    def test_numbers_a_check_one_past_the_highest_check_of_its_record(self):
        self.assertIn("`<k>` is one more than the highest existing check of that record", self.text)

    def test_takes_a_surveys_number_and_created_line_from_the_id_script(self):
        self.assertIn("scripts/ids.py new SURVEY`: its first line is `<survey>`, as in `SURVEY-h6w0r3m`, and its second is the `created: <time>` line", self.text)

    def test_stops_a_survey_when_the_hubs_head_is_detached(self):
        self.assertIn("`git -C <hub> rev-parse --abbrev-ref HEAD`. When it prints `HEAD`, the hub is on a detached HEAD", self.text)

    def test_writes_a_surveys_id_and_created_time_in_its_header(self):
        self.assertIn("--- id: :feat/x:SURVEY-h6w0r3m created: 2026-10-30T16:05:00.250Z --- # Survey: src/export", self.text)

    def test_writes_whole_ids_on_the_checked_line_and_after_for(self):
        self.assertIn("Checked 2026-10-16: :feat/x:BRIEF-4tn8v2c. Supporting:", self.text)
        self.assertIn("For: :feat/x:BRIEF-4tn8v2c.", self.text)

    def test_describes_no_older_file_name_or_counted_survey_number(self):
        for older in ("<subject>-<k>", "SURVEY-<k>", "highest existing survey", "old id", "R13-1.md"):
            with self.subTest(older=older):
                self.assertNotIn(older, self.text)


class BuildingCommitStepTest(unittest.TestCase):
    def setUp(self):
        self.text = text_of(PLUGIN, "skills", "building", "SKILL.md")

    def test_commits_with_the_commit_script(self):
        self.assertIn("scripts/commit.py <worktree> <files>", self.text)

    def test_says_the_script_adds_the_assisted_by_trailer(self):
        self.assertIn("adds the trailer `Assisted-by: Matthias' clerk-dev <version>`", self.text)


class CommitsGuideTest(unittest.TestCase):
    def setUp(self):
        self.text = text_of(PLUGIN, "skills", "review", "commits.md")

    def test_asks_for_the_assisted_by_trailer_with_the_plugin_version(self):
        self.assertIn("Every commit a skill writes ends with the trailer `Assisted-by: Matthias' clerk-dev <version>`", self.text)

    def test_puts_it_before_the_attribution_lines_the_session_adds(self):
        self.assertIn("before any attribution lines the session adds", self.text)

    def test_leaves_the_users_own_commits_without_it(self):
        self.assertIn("The user's own commits get none.", self.text)


class ReadmeTest(unittest.TestCase):
    def setUp(self):
        self.text = text_of(ROOT, "README.md")

    def test_says_how_to_turn_the_hooks_on(self):
        self.assertIn("git config core.hooksPath .githooks", self.text)

    def test_says_to_merge_into_main_with_merge_commits(self):
        self.assertIn("git config branch.main.mergeoptions --no-ff", self.text)

    def test_says_how_to_bump(self):
        self.assertIn("scripts/bump-version.py <patch|minor|major>", self.text)


class PromptPathsTest(unittest.TestCase):
    LEDGER = re.compile(r"\.ledger/")
    OLD_PATH = re.compile(
        r"\.clerk-dev/(?:latest|<label>|\d{8}-|build\.md|passes\.md|deferred\.md|workspace\.md"
        r"|status-seen-backlog|feature/|pr-body\.md|pr-description\.generated\.md|pr-draft-notes\.md)"
    )

    def prompt_files(self):
        found = glob.glob(os.path.join(PLUGIN, "skills", "**", "*.md"), recursive=True)
        found += glob.glob(os.path.join(PLUGIN, "agents", "**", "*.md"), recursive=True)
        return found + [os.path.join(ROOT, "README.md")]

    def offenders(self, pattern):
        hits = []
        for path in self.prompt_files():
            with open(path, encoding="utf-8") as f:
                for number, line in enumerate(f, 1):
                    if pattern.search(line):
                        hits.append(f"{os.path.relpath(path, ROOT)}:{number}")
        return hits

    def test_no_prompt_names_a_ledger_path(self):
        self.assertEqual(self.offenders(self.LEDGER), [])

    def test_no_prompt_names_an_old_plugin_owned_path(self):
        self.assertEqual(self.offenders(self.OLD_PATH), [])
