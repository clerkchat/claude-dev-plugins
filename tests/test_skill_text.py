import glob
import os
import re
import unittest

from helpers import PLUGIN, ROOT, ids, referring_files, skill_text, skill_words
import loading
import paths

pr_posted = loading.load_script("pr-posted.py")


def text_of(*parts):
    with open(os.path.join(*parts), encoding="utf-8") as f:
        return " ".join(f.read().split())


class ReviewTriageStepFourTest(unittest.TestCase):
    def setUp(self):
        self.text = skill_words("review-triage")

    def test_runs_render_body_after_writing_the_sentence(self):
        self.assertIn("post-review.py <run> --repo <worktree> --render-body", self.text)

    def test_tells_the_user_the_whole_file_is_theirs_to_edit(self):
        self.assertIn("the whole file is theirs to edit", self.text)


class ReviewSkillTest(unittest.TestCase):
    def setUp(self):
        self.text = skill_words("review")

    def test_ends_the_plan_with_a_not_run_table(self):
        self.assertIn("## Not run | lens | cause |", self.text)

    def test_writes_the_table_with_no_rows_for_a_pass(self):
        self.assertIn("always empty with `--pass`", self.text)

    def test_lists_the_review_file_as_the_sentence_and_the_rendered_block(self):
        self.assertIn("`review.md` the review body (the drafted sentence, then the range line and the how-reviewed block `--render-body` writes)", self.text)


FLAG_WITH_HASH_ID = re.compile(r"--(?:set|instruct|note|close|keep-open|recheck|posted|update-published|group|ungroup)[ =]#")


class FindingIdWording:
    parts = ()

    def setUp(self):
        self.text = text_of(PLUGIN, *self.parts)

    def test_names_no_finding_by_a_hash_and_id_in_a_flag(self):
        self.assertIsNone(FLAG_WITH_HASH_ID.search(self.text))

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


class ReviewSkillTypedFindingTest(unittest.TestCase):
    def setUp(self):
        self.text = skill_words("review")

    def test_takes_a_prefix_of_at_least_four_characters(self):
        self.assertIn("a prefix of its number of at least four characters", self.text)

    def test_passes_a_finding_id_as_printed_never_a_typed_bare_number(self):
        self.assertIn("never a bare number the user typed", self.text)


class ReviewFixSkillTypedFindingTest(unittest.TestCase):
    def setUp(self):
        self.text = skill_words("review-fix")

    def test_resolves_the_typed_text_with_the_names_script(self):
        self.assertIn("with `records.py names <worktree> <text>`", self.text)

    def test_asks_which_finding_when_the_user_typed_a_bare_number(self):
        self.assertIn("when the user typed a bare number, ask which finding they mean", self.text)


class RunFilesNamedByMergedIdTest(unittest.TestCase):
    def test_no_prompt_names_a_run_file_by_a_bare_id(self):
        self.assertEqual(lines_with(r"/<id>\.|\{#<id>\}"), [])


class DesignCheckFilesTest(unittest.TestCase):
    def setUp(self):
        self.text = skill_words("design-check")

    def test_names_a_check_after_its_record_and_the_checks_number(self):
        self.assertIn("the first check is `<checks>/BRIEF-4tn8v2c.CHECK-1.md`, with its own files in `<checks>/BRIEF-4tn8v2c.CHECK-1/`", self.text)

    def test_numbers_a_check_one_past_the_highest_check_of_its_record(self):
        self.assertIn("`<k>` is one more than the highest existing check of that record", self.text)

    def test_takes_a_surveys_number_and_created_line_from_the_id_script(self):
        self.assertIn(
            "scripts/ids.py new SURVEY`: its first line is `<survey>`, as in `SURVEY-h6w0r3m`, and its second is the `created: <time>` line", self.text
        )

    def test_stops_a_survey_when_the_hubs_head_is_detached(self):
        self.assertIn("`git -C <hub> rev-parse --abbrev-ref HEAD`. When it prints `HEAD`, the hub is on a detached HEAD", self.text)

    def test_writes_a_surveys_id_and_created_time_in_its_header(self):
        self.assertIn("--- id: :feat/x:SURVEY-h6w0r3m created: 2026-10-30T16:05:00.250Z --- # Survey: src/export", self.text)

    def test_writes_whole_ids_on_the_checked_line_and_after_for(self):
        self.assertIn("Checked 2026-10-16: :feat/x:BRIEF-4tn8v2c. Supporting:", self.text)
        self.assertIn("For: :feat/x:BRIEF-4tn8v2c.", self.text)

    def test_names_no_id_form_by_whole(self):
        self.assertNotIn("whole id", self.text)

    def test_names_a_check_by_its_records_id_plus_check_number(self):
        self.assertIn("a check is named by its record's id plus `.CHECK-<k>`", self.text)

    def test_describes_no_older_file_name_or_counted_survey_number(self):
        for older in ("<subject>-<k>", "SURVEY-<k>", "highest existing survey", "old id", "R13-1.md"):
            with self.subTest(older=older):
                self.assertNotIn(older, self.text)


class BuildingCommitStepTest(unittest.TestCase):
    def setUp(self):
        self.text = skill_words("building")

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


class PrDraftSkillTest(unittest.TestCase):
    def setUp(self):
        self.text = skill_words("pr-draft")

    def test_files_a_picked_follow_up_with_its_origin(self):
        command = re.search(r"backlog\.py add [^`]*", self.text).group(0)
        self.assertIn('--origin "<repo> <sha>"', command)

    def test_looks_up_a_stacked_pull_request_in_its_own_repository(self):
        self.assertIn("gh pr view <branch without origin/> -R <owner>/<repo>", self.text)

    def test_refers_only_to_steps_it_has(self):
        steps = set(re.findall(r"## (\d+)\. ", self.text))
        self.assertLessEqual(set(re.findall(r"\bsteps? (\d+)", self.text)), steps)

    def test_modes_cite_refine_and_post_by_their_step_numbers(self):
        for mode in ("Refine", "Post"):
            with self.subTest(mode=mode):
                number = re.search(rf"## (\d+)\. {mode} ", self.text).group(1)
                self.assertIn(f"**{mode}** (step {number})", self.text)

    def test_runs_only_subcommands_pr_posted_has(self):
        subcommands = set(re.findall(r"pr-posted\.py ([a-z-]+) WORKTREE", pr_posted.__doc__))
        self.assertLessEqual(set(re.findall(r"pr-posted\.py ([a-z-]+)", self.text)), subcommands)

    def test_opens_a_discussion_comment_with_the_marker_pr_posted_reads(self):
        self.assertIn(pr_posted.discussion_marker("<file name>"), self.text)

    def test_asks_paths_only_for_names_it_prints(self):
        names = set(re.findall(r"paths\.py '?<worktree>'? ([a-z-]+)", self.text))
        self.assertLessEqual(names, set(paths.PRINTABLE))

    def test_keeps_the_style_guide_at_1600_words_or_fewer(self):
        style = text_of(PLUGIN, "skills", "pr-draft", "style.md")
        self.assertLessEqual(len(style.split()), 1600)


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


COUNTED_PART_KINDS = (ids.CHECK, ids.Q)
RECORD_KINDS = "|".join([*(kind for kind in ids.KINDS if kind not in COUNTED_PART_KINDS), "IDEAS"])
OLD_ID_FORMS = {
    "an id with a counted number": rf"\b(?:{RECORD_KINDS})-\d+(?![0-9A-Za-z])",
    "a placeholder that counts": rf"\b(?:{RECORD_KINDS})-(?:<[nkm]>|<new>|[nN]\b)",
    "a backlog id with one colon": r"[\w.-]+:BL-|<repo>:BL",
    "a finding by number": r"\b[Ff]indings? \d|\bfix \d|<run> [N0-9]|<run> <n>|\bfinding numbers?\b|--set N=|--note N=|--instruct N=|--finding \"?\w+ \d",
    "a check named by a dash and a count": r"\b[A-Z]+-\d+-\d+(?:\.|\b)",
    "an older letter id": r"\b[RBMPIDQ]\d+\b",
    "a file named by a sequence number": r"\b\d{3}-brainstorm|SURVEY-\d",
    "the seen mark as a number": r"<repo> <n>|highest `?BL-n",
    "a claim that older ids resolve": r"older ids|still resolve|type: (?:spec|capabilities)",
}


def lines_with(pattern):
    hits = []
    for path in referring_files():
        with open(path, encoding="utf-8") as f:
            for number, line in enumerate(f, 1):
                if re.search(pattern, line):
                    hits.append(f"{os.path.relpath(path, ROOT)}:{number}")
    return hits


class PromptFilesHoldNoOldIdFormTest(unittest.TestCase):
    def test_no_prompt_file_holds_an_old_form(self):
        for form, pattern in OLD_ID_FORMS.items():
            with self.subTest(form=form):
                self.assertEqual(lines_with(pattern), [])


class NamingIdsSectionTest(unittest.TestCase):
    def setUp(self):
        text = text_of(PLUGIN, "skills", "review", "tracking.md")
        self.section = text[text.index("### Naming ids") : text.index("## Items")]

    SENTENCES = (
        "A branch is not renamed once ids exist",
        "An id has one canonical form, `<repository>:<branch>:<KIND>-<number>`",
        "`web-app::BL-k3f9xa2`",
        "`:feat/x:DEC-x7qa4tn`",
        "`web-app:feat/x:BUILD-2c8v5kd`",
        "Files and command output hold the canonical form",
        "An id said to the user is in its short form",
        "it is never bare",
        "`records.py names <worktree> <id>...`",
        "`<token>: more than one id: <id> or <id>`",
        "`<token>: unknown`",
        "The user may type an id in any case, without the dash, or with only a prefix of its number",
        "Hand what they typed to the command as typed",
        "put them to the user, each with its name",
        "is written in its canonical form",
        "STORM (brainstorm)",
        "F (finding)",
    )

    def test_says_each_part_of_the_rule(self):
        for sentence in self.SENTENCES:
            with self.subTest(sentence=sentence):
                self.assertIn(sentence, self.section)

    def test_names_the_home_of_a_finding_for_a_worktree_and_a_feature_run(self):
        self.assertIn("`api:feat/x:F-k3f9xa2`", self.section)
        self.assertIn("`:feat/x:F-k3f9xa2`", self.section)

    def test_asks_for_at_least_four_characters_of_a_typed_number(self):
        self.assertIn("A prefix of the number needs at least four characters", self.section)

    def test_passes_a_finding_id_as_printed_never_a_typed_bare_number(self):
        self.assertIn("a finding's id is passed as a script printed it, never a bare number the user typed", self.section)

    def test_puts_an_id_in_single_quotes_in_a_command(self):
        self.assertIn("put an id in single quotes in every command a session builds", self.section)


class SharedTalkingToTheUserLineTest(unittest.TestCase):
    LINE = (
        'When talking to the user, follow "Talking to the user" in `skills/review/tracking.md`: the feature first, '
        "the bookkeeping last or not at all, a choice opening with its situation and a worked example, and ids named: "
        "every id (DEC-x7qa, BUILD-9bz3, BL-k3f9, PASS-7qm2, F-k3f9) is said in its short form with a gloss of what it is "
        "on its first mention in each message, including in relayed subagent reports, list items, and labels; "
        "get the short form and the gloss with `records.py names`."
    )

    def test_is_the_same_line_in_every_skill_that_carries_it(self):
        carriers = lines_with(r"^When talking to the user, follow")
        self.assertTrue(carriers)
        self.assertEqual(lines_with("^" + re.escape(self.LINE) + "$"), carriers)


class RecordsGuideIdsTest(unittest.TestCase):
    def setUp(self):
        self.text = text_of(PLUGIN, "skills", "feature", "records.md")

    def test_shows_a_record_a_check_and_a_survey_by_file_name(self):
        for name in ("DEC-x7qa4tn-decision-<slug>.md", "BRIEF-4tn8v2c.CHECK-1.md", "SURVEY-h6w0r3m.md"):
            with self.subTest(name=name):
                self.assertIn(name, self.text)

    def test_says_an_id_is_the_hub_branch_the_kind_and_a_random_number(self):
        self.assertIn("An id is `:<hub branch>:<KIND>-<number>`, with a random number", self.text)
        self.assertIn('"Naming ids" in `skills/review/tracking.md` gives the forms an id takes', self.text)

    def test_heads_a_record_as_the_script_writes_it(self):
        self.assertIn("# :feat/x:BRIEF-4tn8v2c. Export status endpoint", self.text)

    def test_names_a_backlog_item_by_repository(self):
        self.assertIn("`<repo>::BL-<number>`", self.text)

    def test_says_the_overview_stamp_is_a_time(self):
        self.assertIn("holds the time the overview was stamped", self.text)

    def test_lists_no_older_single_letter_as_an_id_prefix(self):
        self.assertNotIn("older single letters", self.text)


class SeenMarkWordingTest(unittest.TestCase):
    MARK = "one `<store name> <time>` line per backlog store"

    def test_describes_the_mark_in_the_tracking_table(self):
        self.assertIn(self.MARK, text_of(PLUGIN, "skills", "review", "tracking.md"))

    def test_describes_the_mark_in_the_status_skill(self):
        self.assertIn(self.MARK, skill_words("status"))


class RoleTextTest(unittest.TestCase):
    ROLE_TABLE = "| | author | reviewer |"

    def setUp(self):
        self.tracking = text_of(PLUGIN, "skills", "review", "tracking.md")

    def test_tracking_gives_the_role_line_in_the_branch_notes_format(self):
        self.assertIn("# Branch notes Role: author ## Purpose", self.tracking)

    def test_tracking_states_what_each_role_changes_once(self):
        self.assertEqual(self.tracking.count(self.ROLE_TABLE), 1)

    def test_tracking_reads_and_sets_the_role_only_through_the_records_script(self):
        self.assertIn("records.py role <worktree> --set author|reviewer", self.tracking)

    def test_tracking_infers_the_role_without_waiting(self):
        self.assertIn("Ask only when the evidence conflicts", self.tracking)

    def test_skills_cite_the_role_text_instead_of_restating_the_table(self):
        for name in ("building", "pass", "review-triage", "review", "review-fix", "deliberate"):
            self.assertNotIn(self.ROLE_TABLE, skill_words(name), name)

    def test_building_stops_a_milestone_by_role(self):
        text = skill_words("building")
        self.assertIn("In the author role, run it to completion with no pause between steps", text)
        self.assertIn("In the reviewer role, and while it is `unset`", text)

    def test_building_asks_once_whether_a_reviewer_is_now_the_author(self):
        self.assertIn("ask once whether the role is now author", skill_words("building"))

    def test_building_makes_an_offered_refactor_only_in_the_author_role(self):
        self.assertIn("`refactor:` entry that is an offered refactor goes to Intake as a request", skill_words("building"))

    def test_pass_cites_the_milestone_stops_instead_of_listing_them(self):
        self.assertNotIn("severity: (blocker|major)", skill_words("pass"))

    def test_the_role_table_gives_a_discuss_finding_post_in_the_reviewer_role(self):
        self.assertIn(
            "is suggested Discuss, never Fix, in the author role and Post in the reviewer role",
            " ".join(open(os.path.join(PLUGIN, "skills", "review", "tracking.md"), encoding="utf-8").read().split()),
        )

    def test_triage_and_deliberate_cite_the_discuss_first_rule(self):
        for name in ("review-triage", "deliberate"):
            with self.subTest(skill=name):
                self.assertIn("Discuss first rule", skill_words(name))

    def test_review_shows_the_role_with_the_purpose(self):
        self.assertIn("Show the Role line with it", skill_words("review"))

    def test_review_fix_defers_a_separate_pull_request_finding_in_either_role(self):
        self.assertIn("Both hold in either role", skill_words("review-fix"))

    def test_tracking_gives_the_subsumption_verdicts_a_row(self):
        self.assertIn("| Subsumption review verdicts | built without asking | inventory shown, picked verdicts built |", self.tracking)


class RerunFirstTextTest(unittest.TestCase):
    EFFECTS = "sending a message, placing a call, charging money, notifying a person, or writing to a customer's system"

    def test_writing_code_lists_the_five_effects(self):
        self.assertIn(self.EFFECTS, skill_words("writing-code"))

    def test_protocol_lists_the_five_effects(self):
        self.assertIn(self.EFFECTS, skill_words("review-protocol"))

    def test_both_copies_count_only_a_marker_committed_before_the_send(self):
        for name in ("writing-code", "review-protocol"):
            with self.subTest(skill=name):
                self.assertIn("A marker written after the send does not count", skill_words(name))

    def test_both_copies_count_a_rerun_only_when_something_starts_it(self):
        for name in ("writing-code", "review-protocol"):
            with self.subTest(skill=name):
                self.assertIn("A rerun handles a failure only when something starts it", skill_words(name))

    def test_protocol_states_rerun_first_for_every_lens(self):
        self.assertIn("Rerun first holds for every lens", skill_words("review-protocol"))

    def test_pass_items_follow_rerun_first(self):
        self.assertIn('section "Rerun first" says; otherwise the item is to make the rerun converge', skill_words("pass"))

    def test_building_finding_entry_names_rerun_first(self):
        self.assertIn("follow rerun first in the `writing-code` skill", skill_words("building"))

    def test_builder_reports_a_rerun_in_place_of_a_defense_as_a_deviation(self):
        self.assertIn('section "Rerun first" holds over a handoff that asks for a defense', text_of(PLUGIN, "agents", "builder.md"))

    def test_side_effects_lens_holds_over_rerun_first(self):
        self.assertIn("rerun first meets a step that is not rerun-safe, this lens holds", text_of(PLUGIN, "agents", "lens-side-effects.md"))


class HandoffNamingAnEdgeCaseTextTest(unittest.TestCase):
    def test_writing_code_follows_it_ahead_of_guidance_and_siblings(self):
        words = " ".join(skill_words("writing-code").split())
        self.assertIn("1. A handoff, a brief requirement, or a user's decision that names how to handle the case is followed, and nothing is raised", words)

    def test_builder_puts_it_ahead_of_the_sibling_code(self):
        words = " ".join(text_of(PLUGIN, "agents", "builder.md").split())
        self.assertIn("puts a handoff that names how to handle the case ahead of the sibling code", words)


class SubsumptionReviewTextTest(unittest.TestCase):
    def setUp(self):
        self.building = skill_words("building")

    def test_protocol_lists_focus_under_its_inputs(self):
        self.assertIn("- `FOCUS`: present when the prompt asks for one inventory", skill_words("review-protocol"))

    def test_building_launches_the_lens_with_focus_defenses(self):
        self.assertIn("`FOCUS: defenses`", self.building)

    def test_building_runs_it_before_complete(self):
        self.assertLess(self.building.index("5. **Subsumption review**"), self.building.index("6. **Complete**"))

    def test_building_records_the_result(self):
        self.assertIn("build.py subsumption <worktree> MILE-2c8v --kept <k> --removed <r> --simplified <s>", self.building)

    def test_building_runs_it_when_asked(self):
        self.assertIn('"run the subsumption review"', self.building)

    def test_building_gives_the_lens_the_kept_list(self):
        self.assertIn("as `KEPT` what `build.py kept <worktree> MILE-2c8v` prints", self.building)

    def test_building_records_each_kept_defense(self):
        self.assertIn('`build.py keep <worktree> MILE-2c8v "<defense> at <path:line>" --why "<reason>"`', self.building)

    def test_building_records_a_review_over_review_fixes(self):
        self.assertIn("The one exception is a review over review fixes", self.building)

    def test_the_lens_keeps_a_defense_the_kept_list_names(self):
        self.assertIn("a defense the prompt's `KEPT` list names", " ".join(text_of(PLUGIN, "agents", "lens-tech-debt.md").split()))


class GrowingAnItemTextTest(unittest.TestCase):
    def test_plans_the_milestone_when_its_work_begins(self):
        self.assertIn("Plan the milestone itself only when its work begins", skill_words("building"))


class TypesThatMatchTheValueTest(unittest.TestCase):
    def setUp(self):
        self.body = skill_text("writing-code").split("## Types that match the value")[1].split("\n## ")[0]
        self.section = " ".join(self.body.split())

    def test_names_the_three_cases(self):
        for phrase in ("only some code paths fill", "not one signature that varies by mode", "A partial load returns a type"):
            self.assertIn(phrase, self.section)

    def test_holds_exactly_one_code_example(self):
        self.assertEqual(self.body.count("```"), 2)

    def test_names_no_library_utility_type_or_setting(self):
        for word in ("TypeORM", "Pick", "Omit", "Partial<", "strictNullChecks"):
            self.assertNotIn(word, self.section)


class ScratchEditSizingTest(unittest.TestCase):
    def setUp(self):
        self.text = skill_words("building")
        self.sizing = next(p for p in self.text.split("\n\n") if "scratch edit" in p)
        self.sizing = " ".join(self.sizing.split())

    def test_sizes_a_widely_used_type_by_a_scratch_edit_not_a_grep(self):
        self.assertIn("a grep", self.sizing)
        self.assertIn("counting what breaks", self.sizing)

    def test_reverses_the_scratch_edit_by_hand(self):
        self.assertIn("by hand", self.sizing)
        self.assertIn("never with a git command", self.sizing)


class StackedBranchSkillTextTest(unittest.TestCase):
    def setUp(self):
        self.review = skill_words("review")
        self.tracking = text_of(PLUGIN, "skills", "review", "tracking.md")
        self.manifest = text_of(PLUGIN, "skills", "review", "workspace-manifest.md")
        self.spin_up = skill_words("spin-up")
        self.pr_draft = skill_words("pr-draft")

    def test_no_skill_text_computes_the_merge_base_with_main(self):
        for name, text in (("review", self.review), ("tracking", self.tracking)):
            with self.subTest(name=name):
                self.assertNotIn("git merge-base HEAD origin/<main>", text)

    def test_review_and_tracking_take_base_from_records_base(self):
        self.assertIn("records.py base <worktree>", self.review)
        self.assertNotIn("merge base with the remote main", self.review)
        self.assertIn("scripts/records.py base <worktree>", self.tracking)

    def test_cross_repository_lens_lets_a_filled_main_cell_win(self):
        self.assertIn("unless the row's `Main` cell is filled, which then wins", self.review)

    def test_review_reports_a_lapsed_base_line_and_records_the_base_ref(self):
        self.assertIn("reports that the Base line names a branch that no longer holds", self.review)
        self.assertIn("Record in `scope.md` the base ref", self.review)

    def test_tracking_describes_the_base_line_beside_the_role_line(self):
        self.assertIn("Base: feat/arrival-table", self.tracking)
        self.assertIn("`records.py base <worktree> --set <branch>`", self.tracking)
        self.assertIn("a session that edits the notes keeps it", self.tracking)

    def test_manifest_allows_a_worktree_path_as_hub_and_a_file_of_its_own(self):
        self.assertIn("It may also be the path of a worktree", self.manifest)
        self.assertIn("never a link to another job's file", self.manifest)

    def test_spin_up_names_stacking_in_its_header(self):
        self.assertIn("[--stack | --base <branch>]", self.spin_up)
        self.assertIn("stacked on a feature branch", self.spin_up)

    def test_spin_up_passes_stack_or_base_only_when_asked(self):
        self.assertIn("never add either on your own", self.spin_up)

    def test_spin_up_shows_base_and_hub_lines_before_creating(self):
        self.assertIn("Show both lines before creating", self.spin_up)

    def test_spin_up_lists_the_base_line_and_workspace_file_under_seeding(self):
        self.assertIn("`Base: <base branch>`", self.spin_up)
        self.assertIn("its workspace file", self.spin_up)

    def test_spin_up_says_the_new_worktree_leaves_out_uncommitted_work(self):
        self.assertIn("without any uncommitted work in the base worktree", self.spin_up)

    def test_spin_up_still_names_no_worktree_tooling(self):
        self.assertNotIn("git work ", self.spin_up)

    def test_pr_draft_reads_the_base_line_between_the_pull_request_and_the_reflog(self):
        section = self.pr_draft.split("## 2. The base")[1].split("## 3.")[0]
        pull_request = section.index("else the open pull request's base")
        base_line = section.index("`stacked on:`")
        reflog = section.index("git reflog show")
        closest = section.index("closest branch")
        self.assertLess(pull_request, base_line)
        self.assertLess(base_line, reflog)
        self.assertLess(reflog, closest)
        self.assertIn("origin/<that branch>", section)
        self.assertIn("say so in one line in the report", section)
