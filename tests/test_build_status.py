import os
import re
import shutil
import stat
import unittest
from unittest import mock

from helpers import (
    StartsFromTemplate,
    branch_notes,
    TempCase,
    add_backlog_item,
    clone,
    count_git_runs,
    created,
    git,
    init_repo,
    pass_id,
    read_feature_md,
    record_id,
    records,
    ref_id,
    run_ok,
    run_script,
    short_id,
    typed_id,
    write_backlog_item,
    write_feature_md,
    write_file,
    write_record,
    write_workspace,
)
import build
import config
import paths


def plan_body(brief_five, decision_one, decision_three):
    return (
        f"1. Piece one, spec {brief_five}. Done: when five is built.\n"
        "2. Piece two, the second thing. Done: when it is.\n"
        f"3. Piece three, decisions {decision_one} and {decision_three}. Done: when both are.\n"
        f"4. Piece four, decision {decision_one}. Done: when {decision_three} is.\n"
        "5. Piece five, nothing named. Done: never."
    )


SPEC_BODY = "## Requirements\n\n1. {a}.\n2. {b}.\n\n## Baseline\n\nClean."


def overview(brief_five):
    return f"""# Overview

## Plan

| Piece | Spec | Built |
|---|---|---|
| 1 Piece one | {brief_five} | 2 of 2 built |
| 2 Piece two | none | built, abc1234 |
| 3 Piece three | none | not started |
| 4 Piece four | none | Built |
"""


def digest_head(repo, record_id):
    for line in repo.digest().splitlines():
        if line.startswith(f"===== {record_id} "):
            return line
    raise AssertionError(f"no digest line for {record_id}")


def progress_section(repo):
    lines = repo.digest().splitlines()
    start = lines.index("# Build progress")
    end = lines.index("# Ideas")
    return "\n".join(lines[start : end + 1])


class StatusCase(StartsFromTemplate, TempCase):
    def build_template(self):
        self.repo = self.registered_repo("work", "api")
        self.repo.git("checkout", "-q", "-b", "feat")
        root = self.repo.path
        write_feature_md(root)
        self.decision_one = write_record(root, 1, "decision", "Decision one", body="## Decision\n\nOne.")
        self.decision_three = write_record(root, 3, "decision", "Decision three", body="## Decision\n\nThree.")
        self.brief_five = write_record(root, 5, "brief", "Spec five", body=SPEC_BODY.format(a="Five one", b="Five two"))
        self.brief_six = write_record(root, 6, "brief", "Spec six", body=SPEC_BODY.format(a="Six one", b="Six two"))
        self.brief_nine = write_record(root, 9, "brief", "Spec nine", body=SPEC_BODY.format(a="Nine one", b="Nine two"))
        self.plan = write_record(root, 4, "plan", "Active plan", body=plan_body(self.brief_five, self.decision_one, self.decision_three))
        with open(paths.overview(root), "w") as f:
            f.write(overview(self.brief_five))
        self.c1 = self.repo.commit("feat: decision one")
        self.c2 = self.repo.commit("feat: plan step two")
        self.c3 = self.repo.commit("feat: spec six")
        self.c4 = self.repo.commit("feat: spec five")
        self.c5 = self.repo.commit("feat: unlogged work")
        self.step = ref_id(self.plan, 2)
        self.decision_entry = self.repo.logged("built", self.decision_one, "--commit", self.c1)
        self.step_entry = self.repo.logged("built", self.step, "--commit", self.c2)
        self.brief_entry = self.repo.logged("built", self.brief_six, "--commit", self.c3)
        self.piece_entry = self.repo.logged("add", "Five piece", "--spec", self.brief_five, "--reqs", "1,2")
        self.repo.build_ok("done", self.piece_entry, "--commit", self.c4)

    def implementation(self, repo=None):
        return (repo or self.repo).status_ok("--focus", "implementation")

    def everything(self, repo=None):
        return (repo or self.repo).status_ok()

    def short(self, canonical):
        return short_id(self.repo.path, canonical)


class DigestBuiltMarkTests(StatusCase):
    def test_a_decision_an_entry_names_reads_built_yes_with_its_commit(self):
        self.assertTrue(digest_head(self.repo, self.decision_one).endswith(f"; built: yes ({self.c1}))"))

    def test_a_decision_no_entry_names_reads_built_no(self):
        self.assertTrue(digest_head(self.repo, self.decision_three).endswith("; built: no)"))

    def test_a_spec_built_through_pieces_reads_built_yes(self):
        self.assertTrue(digest_head(self.repo, self.brief_five).endswith("; built: yes)"))

    def test_a_spec_built_by_a_whole_spec_entry_reads_built_yes(self):
        self.assertTrue(digest_head(self.repo, self.brief_six).endswith("; built: yes)"))

    def test_a_spec_with_nothing_logged_reads_built_no(self):
        self.assertTrue(digest_head(self.repo, self.brief_nine).endswith("; built: no)"))

    def test_a_plan_reads_n_of_m_steps(self):
        self.assertTrue(digest_head(self.repo, self.plan).endswith("; built: 3 of 5 steps (1, 2, 4))"))


class DigestProgressTests(StatusCase):
    def test_per_spec_lines_stay_first(self):
        lines = progress_section(self.repo).splitlines()
        self.assertEqual(lines[2], f"api: {self.brief_five} Spec five: 2 of 2 requirements done")

    def test_records_built_directly_are_listed_per_repository(self):
        self.assertIn(
            f"api: records built directly: {self.decision_one} ({self.c1}), {self.step} ({self.c2}), {self.brief_six} ({self.c3})",
            progress_section(self.repo),
        )

    def test_each_plans_built_steps_come_after_the_records_line(self):
        section = progress_section(self.repo)
        self.assertIn(f"api: {self.plan} steps built: 1, 2, 4", section)
        self.assertGreater(section.index("steps built"), section.index("records built directly"))


class NamesTests(StatusCase):
    def setUp(self):
        super().setUp()
        self.typed_piece = self.piece_entry.lower()
        self.typed_step = self.step.lower()
        self.missing_step = ref_id(self.plan, 9)
        self.missing_requirement = ref_id(self.brief_six, 7)

    def names(self):
        return run_script(
            "records",
            "names",
            self.repo.path,
            self.decision_entry,
            self.step_entry,
            self.typed_piece,
            self.typed_step,
            ref_id(self.brief_five, 1),
            self.missing_step,
            self.missing_requirement,
        )[1]

    def test_a_record_entry_reads_as_a_handoff_for_its_record(self):
        self.assertIn(f"{self.short(self.decision_entry)}: handoff for {self.short(self.decision_one)}: Decision one", self.names())

    def test_a_plan_step_entry_reads_as_a_handoff_for_the_step(self):
        self.assertIn(f"{self.short(self.step_entry)}: handoff for {self.short(self.step)}: Piece two, the second thing", self.names())

    def test_a_brief_handoff_reads_as_a_handoff(self):
        self.assertIn(f"{self.short(self.piece_entry)}: handoff: Five piece", self.names())

    def test_a_plan_step_reference_reads_as_the_steps_piece(self):
        self.assertIn(f"{self.short(self.step)}: step 2 of plan {self.short(self.plan)}: Piece two, the second thing", self.names())

    def test_a_spec_requirement_still_reads_as_a_requirement(self):
        requirement = ref_id(self.brief_five, 1)
        self.assertIn(f"{self.short(requirement)}: requirement of {self.short(self.brief_five)}: Five one", self.names())

    def test_a_missing_step_or_requirement_is_unknown(self):
        names = self.names()
        self.assertIn(f"{self.missing_step}: unknown", names)
        self.assertIn(f"{self.missing_requirement}: unknown", names)


def ideas_section(wt):
    lines = run_ok("records", "digest", wt).splitlines()
    return lines[lines.index("# Ideas") : lines.index("# Open items in active briefs")]


class BacklogIdeasCase(StatusCase):
    def idea(self, title="Phone digits", *extra, wt=None):
        return add_backlog_item(wt or self.repo.path, "idea", title, *extra)

    def backlog(self, *args):
        return run_ok("backlog", args[0], self.repo.path, *args[1:])

    def names(self, *wanted, wt=None):
        return run_ok("records", "names", wt or self.repo.path, *wanted).splitlines()

    def feature_md(self, wt=None):
        run_ok("records", "index", wt or self.repo.path)
        return read_feature_md(self.repo.path)

    def untitled_idea(self):
        return write_backlog_item(self.repo.path, "k3f9xa2", scope="feat", title="")


class DigestIdeasTests(BacklogIdeasCase):
    def test_none_without_ideas(self):
        self.assertEqual(ideas_section(self.repo.path), ["# Ideas", "", "none", ""])

    def test_an_open_idea_reads_parked_with_its_why_and_when(self):
        item = self.idea("Phone digits", "--area", "delivery", "--why", "faster.", "--when", "after launch")
        self.assertIn(f"- {item} (delivery): Phone digits. Status: parked. Why: faster. When: after launch.", ideas_section(self.repo.path))

    def test_an_adopted_idea_reads_its_outcome(self):
        item = self.idea()
        self.backlog("set", item, "adopted", "--ref", self.decision_one)
        self.assertIn(f"- {item} (feature-wide): Phone digits. Status: adopted as {self.decision_one}.", ideas_section(self.repo.path))

    def test_an_idea_for_new_work_is_left_out(self):
        self.idea("Later", "--scope", "new")
        self.assertEqual(ideas_section(self.repo.path), ["# Ideas", "", "none", ""])

    def test_an_idea_without_a_title_still_reads(self):
        item = self.untitled_idea()
        self.assertIn(f"- {item} (feature-wide): . Status: parked. Why: -. When: -.", ideas_section(self.repo.path))


class IndexIdeasTests(BacklogIdeasCase):
    def test_lists_the_parked_ideas_with_area_and_title(self):
        item = self.idea("Phone digits", "--area", "delivery")
        text = self.feature_md()
        self.assertIn("Parked, 1, in the backlog", text)
        self.assertIn(f"- **{item}** (delivery): Phone digits", text)

    def test_is_left_out_without_parked_ideas(self):
        item = self.idea()
        self.backlog("set", item, "dropped", "--ref", "not needed")
        self.assertNotIn("## Ideas", self.feature_md())

    def test_an_idea_without_a_title_still_lists(self):
        item = self.untitled_idea()
        self.assertIn(f"- **{item}**: \n", self.feature_md())


class BacklogNamesTests(BacklogIdeasCase):
    def setUp(self):
        super().setUp()
        self.item = self.idea()

    def test_a_backlog_id_reads_as_its_kind_status_and_title(self):
        self.assertEqual(self.names(self.item), [f"{self.short(self.item)}: idea (open): Phone digits"])

    def test_a_follow_up_reads_as_a_follow_up(self):
        follow_up = add_backlog_item(self.repo.path, "followup", "Send exportId", "--origin", "web abc1234")
        self.assertEqual(self.names(follow_up), [f"{self.short(follow_up)}: follow-up (owed): Send exportId"])

    def test_a_typed_id_reads_as_the_item_it_names(self):
        self.assertEqual(self.names(typed_id(self.item)), [f"{self.short(self.item)}: idea (open): Phone digits"])

    def test_the_old_idea_and_follow_up_ids_are_unknown(self):
        self.assertEqual(self.names("IDEA-1", "F3"), ["IDEA-1: unknown", "F3: unknown"])

    def test_the_gloss_names_a_backlog_id_on_its_first_mention(self):
        shown = self.short(self.item)
        self.assertEqual(
            records.gloss(self.repo.path, f"Take {self.item}, then {self.item} again.", records.feature_ids(self.repo.path)),
            f"Take {shown} (idea (open): Phone digits), then {shown} again.",
        )


class AnotherRepositoryCase(BacklogIdeasCase):
    def setUp(self):
        super().setUp()
        self.web = self.registered_repo("web", with_origin=False)
        write_workspace(self.web.path, [("api", self.repo.path), ("web", self.web.path)], hub="api")
        self.item = self.idea()


class WhenTheWorktreeIsInAnotherRepositoryTests(AnotherRepositoryCase):
    def test_names_reads_the_hubs_backlog(self):
        self.assertEqual(self.names(self.item, wt=self.web.path), [f"{short_id(self.web.path, self.item)}: idea (open): Phone digits"])

    def test_the_digest_names_the_hubs_idea(self):
        self.assertIn(f"- {self.item} (feature-wide): Phone digits. Status: parked. Why: -. When: -.", ideas_section(self.web.path))

    def test_the_index_names_the_hubs_idea(self):
        self.assertIn(f"- **{self.item}**: Phone digits", self.feature_md(wt=self.web.path))


class WhenBothStoresHoldTheSameNumberTests(AnotherRepositoryCase):
    def setUp(self):
        super().setUp()
        self.hub_item = write_backlog_item(self.repo.path, "k3f9xa2", scope="feat", title="Hub's own")
        self.web_item = write_backlog_item(self.web.path, "k3f9xa2", repo="web", title="Web's own")

    def test_names_lists_both_ids_a_typed_id_names(self):
        self.assertEqual(self.names("BL-k3f9", wt=self.web.path), [f"BL-k3f9: more than one id: {self.hub_item} or {self.web_item}"])

    def test_names_reads_each_whole_id(self):
        self.assertEqual(
            self.names(self.hub_item, self.web_item, wt=self.web.path), [f"{self.hub_item}: idea (open): Hub's own", f"{self.web_item}: idea (open): Web's own"]
        )


class DesignViewTests(StatusCase):
    def design(self):
        return self.repo.status_ok("--focus", "design")

    def test_a_built_cell_reads_built_without_a_brief_with_its_commit(self):
        self.assertIn("- 2 Piece two: built without a brief (abc1234)", self.design())

    def test_a_built_cell_with_no_commit_reads_built_without_a_brief(self):
        out = self.design()
        self.assertIn("- 4 Piece four: built without a brief", out)
        self.assertNotIn("4 Piece four: built without a brief (", out)

    def test_a_design_is_older_than_a_decision_made_after_it_whatever_their_numbers(self):
        design = write_record(self.repo.path, "z000001", "design", "Delivery shape", extra="area: delivery\n", at=20)
        write_record(self.repo.path, "0000aaa", "decision", "Poll instead", extra="area: delivery\n", at=21)
        self.assertIn(f"- delivery: 1 active decision, design {self.short(design)} (design: Delivery shape), older than 1 decision", self.design())

    def test_a_row_with_no_brief_and_not_built_still_needs_one(self):
        self.assertIn("- 3 Piece three: no brief", self.design())

    def test_the_write_the_brief_step_names_only_the_unbuilt_row(self):
        out = self.design()
        self.assertIn("Write the brief for 3 Piece three, next in the plan without one.", out)
        self.assertNotIn("Write the brief for 2", out)
        self.assertNotIn("more after it", out)


class AuditTests(StatusCase):
    def test_only_the_unlogged_commit_is_listed(self):
        out = self.implementation()
        self.assertIn("- Commits on the branch: 5, 1 not in the build log:", out)
        self.assertIn(f"`{self.repo.git('rev-parse', '--short=9', self.c5)}` feat: unlogged work", out)

    def test_a_whole_spec_entry_is_not_reported_as_none_logged(self):
        out = self.implementation()
        self.assertNotIn(f"{self.short(self.brief_six)} Spec six: 2 requirements, none logged", out)
        self.assertIn(f"{self.short(self.brief_nine)} Spec nine: 2 requirements, none logged as built", out)

    def test_the_log_the_built_work_step_names_requirements_or_records(self):
        self.assertIn(
            'Log the 1 commit already built, each against the requirements it covers or the record it built, so progress is counted: "log the built work".',
            self.implementation(),
        )

    def test_no_re_find_lines_before_a_rebase(self):
        self.assertNotIn("Build log:", self.implementation())


class OtherRepositoryBriefTests(StatusCase):
    def setUp(self):
        super().setUp()
        self.brief_twelve = write_record(
            self.repo.path, 12, "brief", "Spec twelve", extra="repo: elsewhere\n", body=SPEC_BODY.format(a="Twelve one", b="Twelve two")
        )

    def test_is_out_of_scope_when_no_log_names_it(self):
        self.assertNotIn(self.short(self.brief_twelve), self.implementation())

    def test_is_in_scope_when_a_pass_names_it(self):
        write_file(
            paths.passes(self.repo.path),
            f"- [ ] {pass_id(1)}. tests on {self.brief_twelve}\n  - Piece: {self.brief_twelve}\n  - Status: open\n  - Created: {created(1)}\n",
        )
        self.assertIn(f"- {self.short(self.brief_twelve)} Spec twelve: 2 requirements, none logged as built", self.implementation())


class CompleteMilestoneCase(StatusCase):
    def complete_milestone(self, *source):
        milestone = self.repo.logged("milestone", *source, "--passes", "prep")
        started = run_ok("passes", "start", self.repo.path, "prep", "--lenses", "tech-debt", "--piece", self.brief_five)
        run_ok("passes", "end", self.repo.path, started.split()[0])
        self.repo.record_subsumption(milestone)


class WhenACompleteMilestoneHasNoPlanTests(CompleteMilestoneCase):
    def setUp(self):
        super().setUp()
        self.complete_milestone("--brief", self.brief_five, "--piece", "Five")

    def test_shows_it_complete(self):
        self.assertIn("(BRIEF-0000005): complete", self.everything())

    def test_names_no_next_milestone(self):
        self.assertNotIn("go on to the plan's next milestone", self.everything())


class WhenACompleteMilestoneComesFromThePlanTests(CompleteMilestoneCase):
    def setUp(self):
        super().setUp()
        self.complete_milestone("--step", ref_id(self.plan, 1))

    def test_sends_the_session_to_the_plans_next_milestone(self):
        self.assertIn("go on to the plan's next milestone", self.everything())


class WhenTheCompleteMilestonesPlanIsSupersededTests(CompleteMilestoneCase):
    def setUp(self):
        super().setUp()
        self.complete_milestone("--step", ref_id(self.plan, 1))
        write_record(self.repo.path, 4, "plan", "Active plan", status="superseded", body=plan_body(self.brief_five, self.decision_one, self.decision_three))

    def test_names_no_next_milestone(self):
        self.assertNotIn("go on to the plan's next milestone", self.everything())


class WhenThePlansNextMilestoneIsAlreadyLoggedTests(CompleteMilestoneCase):
    def setUp(self):
        super().setUp()
        self.complete_milestone("--step", ref_id(self.plan, 1))
        self.repo.build_ok("milestone", "--step", ref_id(self.plan, 3), "--brief", self.brief_six, "--passes", "prep")

    def test_names_no_next_milestone(self):
        self.assertNotIn("go on to the plan's next milestone", self.everything())


class WhenTheCompleteMilestoneIsThePlansLastStepTests(CompleteMilestoneCase):
    def setUp(self):
        super().setUp()
        self.complete_milestone("--step", ref_id(self.plan, 5), "--brief", self.brief_five)

    def test_names_no_next_milestone(self):
        self.assertNotIn("go on to the plan's next milestone", self.everything())


class HandoffsBuiltSinceTheReviewTests(StatusCase):
    def setUp(self):
        super().setUp()
        run = paths.latest(self.repo.path)
        write_file(os.path.join(run, "merged.md"), "")
        write_file(os.path.join(run, "target.txt"), f"branch\n{self.repo.git('rev-parse', 'main')}\n{self.repo.git('rev-parse', self.c3)}\n")

    def test_lists_each_handoff_under_the_step(self):
        step = re.escape('Check the 1 handoff built since the last review: a pass review, or "re-review the branch".')
        self.assertRegex(self.everything(), rf"{step}\n +- {re.escape(self.short(self.piece_entry))}\b")


class RebaseStatusTests(StatusCase):
    def test_implementation_focus_lists_re_pointed_entries_one_per_line(self):
        self.repo.main_moves()
        entries = "".join(rf"\n  - {self.short(entry)}: .*" for entry in (self.decision_entry, self.step_entry, self.brief_entry, self.piece_entry))
        self.assertRegex(self.implementation(), rf"(?m)^- Build log: 4 entries re-pointed after a rebase:{entries}$")

    def test_re_pointed_commits_count_as_named_in_the_audit(self):
        self.repo.main_moves()
        self.assertIn("- Commits on the branch: 5, 1 not in the build log:", self.implementation())

    def test_focus_all_lists_the_re_pointed_entries(self):
        self.repo.main_moves()
        self.assertRegex(self.everything(), r"(?m)^- Build log: 4 entries re-pointed after a rebase")

    def reword_logged_decision(self):
        sha = self.repo.commit("feat: decision three")
        self.reworded_entry = self.short(self.repo.logged("built", self.decision_three, "--commit", sha))
        self.repo.git("commit", "-q", "--amend", "-m", "feat: decision three, reworded")
        return sha

    def test_an_unlinked_entry_is_listed_with_its_id_old_commit_and_subject(self):
        sha = self.reword_logged_decision()
        self.assertRegex(
            self.implementation(),
            rf'(?m)^- Build log: {self.reworded_entry} .*unlinked, its commit {sha} is not on the branch: "feat: decision three"$',
        )

    def test_an_unlinked_entry_gets_a_re_link_step_before_the_log_step(self):
        self.reword_logged_decision()
        out = self.implementation()
        self.assertRegex(
            out,
            rf'(?m)^[0-9]+\. Re-link {self.reworded_entry} \(Decision three\) by hand to the commit that built it: "re-link {self.reworded_entry} to <sha>"\.$',
        )
        self.assertLess(out.index(f"Re-link {self.reworded_entry}"), out.index("Log the 2 commits"))

    def test_the_old_commit_is_listed_as_not_in_the_log(self):
        self.reword_logged_decision()
        out = self.implementation()
        self.assertIn("- Commits on the branch: 6, 2 not in the build log:", out)
        self.assertIn("feat: decision three, reworded", out)

    def test_focus_all_reports_the_unlinked_entry_and_step(self):
        sha = self.reword_logged_decision()
        out = self.everything()
        self.assertIn(f"unlinked, its commit {sha} is not on the branch", out)
        self.assertRegex(out, rf"(?m)^[0-9]+\. Re-link {self.reworded_entry}")

    def test_after_a_re_link_by_hand_nothing_is_unlinked(self):
        self.reword_logged_decision()
        self.repo.build_ok("relink", self.reworded_entry, "--commit", "HEAD")
        out = self.implementation()
        self.assertNotIn("Build log:", out)
        self.assertIn("- Commits on the branch: 6, 1 not in the build log:", out)
        self.assertNotIn("is merged", out)

    def test_a_merged_branch_says_its_log_is_history_once(self):
        self.repo.squash_merge()
        self.repo.reset_to_origin()
        out = self.implementation()
        self.assertIn("- Build log: the branch is merged; its log is history and is no longer re-pointed.", out)
        self.assertEqual(out.count("Build log:"), 1)
        self.assertIn("- Build log: the branch is merged", self.everything())


class WorkspaceTests(StatusCase):
    def setUp(self):
        super().setUp()
        self.other = self.registered_repo("other", with_origin=False)
        self.other.commit("feat: decision three elsewhere")
        self.other_commit = self.other.head()
        self.write_workspace(self.other.path)
        os.makedirs(paths.ledger(self.other.path), exist_ok=True)
        write_workspace(self.other.path, self.rows(self.other.path), hub="hub")
        self.other.build_ok("built", self.decision_three, "--commit", self.other_commit)

    def rows(self, other_path):
        return [("hub", self.repo.path), ("other", other_path)]

    def write_workspace(self, other_path):
        write_workspace(self.repo.path, self.rows(other_path))

    def test_a_decision_built_in_another_worktree_reads_built(self):
        head = digest_head(self.repo, self.decision_three)
        self.assertIn("; built: yes (", head)
        self.assertIn(self.other_commit, head)

    def test_a_step_whose_records_are_built_across_worktrees_reads_built(self):
        self.assertTrue(digest_head(self.repo, self.plan).endswith("; built: 4 of 5 steps (1, 2, 3, 4))"))

    def test_the_other_worktrees_records_line_names_its_repository(self):
        self.assertIn(f"other: records built directly: {self.decision_three} ({self.other_commit})", progress_section(self.repo))

    def test_the_plan_line_uses_the_built_ness_of_every_worktree(self):
        self.assertIn(f"hub: {self.plan} steps built: 1, 2, 3, 4", progress_section(self.repo))

    def break_other_log(self):
        with open(paths.build_log(self.other.path), "a") as f:
            f.write("garbage line\n")

    def test_a_record_built_in_a_readable_worktree_keeps_its_mark_beside_an_unreadable_log(self):
        self.break_other_log()
        self.assertIn("; built: yes (", digest_head(self.repo, self.decision_one))
        self.assertTrue(digest_head(self.repo, self.brief_five).endswith("; built: yes)"))

    def test_what_no_readable_log_proves_reads_unknown_not_no(self):
        self.break_other_log()
        self.assertTrue(digest_head(self.repo, self.brief_nine).endswith("; built: unknown)"))

    def test_a_plan_keeps_the_steps_proven_built_marked_unknown(self):
        self.break_other_log()
        self.assertTrue(digest_head(self.repo, self.plan).endswith("; built: unknown (at least 3 of 5 steps: 1, 2, 4))"))

    def test_the_unreadable_log_is_reported_and_the_hubs_lines_stay(self):
        self.break_other_log()
        section = progress_section(self.repo)
        self.assertIn("other: (build log unreadable: ", section)
        self.assertIn(f"hub: {self.brief_five} Spec five: 2 of 2 requirements done", section)
        self.assertIn(f"hub: records built directly: {self.decision_one} (", section)

    def test_a_missing_worktree_is_reported_and_other_marks_stay(self):
        gone = self.path("gone")
        self.write_workspace(gone)
        section = progress_section(self.repo)
        self.assertIn(f"other: (worktree {gone} does not exist; its build log is not counted)", section)
        self.assertIn("; built: yes (", digest_head(self.repo, self.decision_one))
        self.assertTrue(digest_head(self.repo, self.brief_nine).endswith("; built: unknown)"))

    def test_a_worktree_row_under_the_home_directory_is_counted(self):
        self.write_workspace("~/other")
        with mock.patch.dict(os.environ, {"HOME": self.tmp}):
            section = progress_section(self.repo)
        self.assertIn(f"other: records built directly: {self.decision_three} ({self.other_commit})", section)

    @unittest.skipIf(os.geteuid() == 0, "root can read a mode 0 directory")
    def test_an_unreadable_worktree_is_reported_and_other_marks_stay(self):
        os.chmod(self.other.path, 0)
        self.addCleanup(os.chmod, self.other.path, stat.S_IRWXU)
        section = progress_section(self.repo)
        self.assertIn(f"other: (worktree {self.other.path} cannot be read; its build log is not counted)", section)
        self.assertIn(f"hub: records built directly: {self.decision_one} (", section)

    def test_with_every_worktree_readable_nothing_is_unknown(self):
        self.assertTrue(digest_head(self.repo, self.brief_nine).endswith("; built: no)"))


class DecisionsOnlyCase(StartsFromTemplate, TempCase):
    def build_template(self):
        self.repo = self.registered_repo("nospec")
        self.repo.git("checkout", "-q", "-b", "feat")
        self.write_decision(self.repo.path)
        self.first = self.repo.commit("feat: built the decision")

    def write_decision(self, root):
        write_feature_md(root)
        self.decision = write_record(root, 1, "decision", "Only decision", body="## Decision\n\nOne.")

    def implementation(self, repo):
        code, out = repo.status("--focus", "implementation")
        self.assertEqual(code, 0, out)
        return out


class DecisionsOnlyTests(DecisionsOnlyCase):
    def test_unlogged_commits_with_no_specs_still_get_the_log_step(self):
        out = self.implementation(self.repo)
        self.assertIn("- Commits on the branch: 1, 1 not in the build log:", out)
        self.assertIn('"log the built work"', out)


class NoUsableBaseTests(DecisionsOnlyCase):
    def test_no_origin_is_not_merged_and_has_no_audit(self):
        bare = self.registered_repo("noorigin", with_origin=False)
        bare.git("checkout", "-q", "-b", "feat")
        self.write_decision(bare.path)
        bare.commit("feat: built with no origin")
        bare.build_ok("built", self.decision, "--commit", "HEAD")
        out = self.implementation(bare)
        self.assertNotIn("Build log:", out)
        self.assertNotIn("Commits on the branch", out)

    def advance_origin(self):
        self.repo.git("push", "-q", "origin", "feat")
        self.repo.main_moves(back_to="feat", rebase=False)

    def test_a_shallow_clone_with_no_merge_base_is_not_merged_and_has_no_audit(self):
        self.advance_origin()
        shallow = clone(
            "file://" + self.repo.origin,
            self.path("shallow"),
            "--depth",
            "1",
            "--no-single-branch",
        )
        self.configure(repos=[("shallow", shallow.path)])
        shallow.git("checkout", "-q", "feat")
        self.write_decision(shallow.path)
        shallow.build_ok("built", self.decision, "--commit", "HEAD")
        out = self.implementation(shallow)
        self.assertNotIn("Build log:", out)
        self.assertNotIn("Commits on the branch", out)
        self.assertNotIn("could not be read", out)

    def test_a_fresh_branch_with_only_a_handed_off_entry_is_not_merged(self):
        fresh = clone(self.repo.origin, self.path("fresh"))
        self.configure(repos=[("fresh", fresh.path)])
        fresh.git("checkout", "-q", "-b", "feat2")
        self.write_decision(fresh.path)
        brief = write_record(fresh.path, 2, "brief", "Brief two", body="## Requirements\n\n1. One.")
        fresh.build_ok("add", "First piece", "--brief", brief, "--reqs", "1")
        self.assertNotIn("is merged", self.implementation(fresh))

    def test_a_detached_head_on_a_branch_commit_keeps_its_range_and_is_not_merged(self):
        self.advance_origin()
        self.repo.build_ok("built", self.decision, "--commit", "HEAD")
        self.repo.git("checkout", "-q", "--detach")
        out = self.implementation(self.repo)
        self.assertIn("- Commits on the branch: 1, 0 not in the build log.", out)
        self.assertNotIn("is merged", out)


class GitFailureTests(DecisionsOnlyCase):
    def test_outside_a_git_repository_status_exits_with_one_line(self):
        self.repo.build_ok("built", self.decision, "--commit", "HEAD")
        outside = self.path("norepo")
        shutil.copytree(paths.clerk_dev(self.repo.path), paths.clerk_dev(outside))
        self.assertEqual(run_script("status", outside, "--focus", "implementation", "--no-mark"), (1, config.NOT_A_REPOSITORY.format(outside)))

    def corrupt_range(self):
        self.repo.build_ok("built", self.decision, "--commit", "HEAD")
        middle = self.repo.git("rev-parse", "HEAD")
        self.repo.commit("feat: tip")
        os.remove(os.path.join(self.repo.path, ".git", "objects", middle[:2], middle[2:]))

    def test_a_corrupt_object_in_the_range_is_a_build_log_error_not_an_empty_range(self):
        self.corrupt_range()
        out = self.implementation(self.repo)
        self.assertIn(
            f"**Implementation:** the build log could not be read: git merge-base HEAD origin/main failed in {self.repo.path}: ",
            out,
        )
        self.assertNotIn("is merged", out)
        self.assertNotIn("Commits on the branch", out)

    def test_focus_all_reports_it_the_same_way(self):
        self.corrupt_range()
        code, out = self.repo.status()
        self.assertEqual(code, 0, out)
        self.assertIn("**Implementation:** the build log could not be read: git merge-base", out)


class BranchBaseTests(TempCase):
    def setUp(self):
        super().setUp()
        self.spawn_git = count_git_runs(self)

    def test_with_a_remote_main_it_is_the_merge_base(self):
        repo = init_repo(self.path("wt"))
        self.assertEqual(build.branch_base(repo.path), repo.git("rev-parse", "HEAD"))

    def test_with_a_remote_main_it_stays_within_the_budget_of_two_git_runs(self):
        repo = init_repo(self.path("wt"))
        build.branch_base(repo.path)
        self.assertEqual(self.spawn_git.call_count, 2)

    def test_with_no_remote_main_it_is_empty(self):
        repo = init_repo(self.path("wt"), with_origin=False)
        self.assertEqual(build.branch_base(repo.path), "")

    def test_with_no_commit_it_is_empty(self):
        unborn = self.path("unborn")
        os.makedirs(unborn)
        git(unborn, "init", "-q", "-b", "main")
        git(unborn, "remote", "add", "origin", unborn)
        git(unborn, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        self.assertEqual(build.branch_base(unborn), "")

    def test_outside_a_git_repository_it_exits_with_gits_message(self):
        outside = self.path("norepo")
        os.makedirs(outside)
        with self.assertRaises(SystemExit) as raised:
            build.branch_base(outside)
        self.assertIn("not a git repository", str(raised.exception.code))

    def test_a_failing_merge_base_exits_with_gits_message(self):
        repo = init_repo(self.path("wt"))
        repo.commit("tip")
        tip = repo.git("rev-parse", "HEAD")
        os.remove(os.path.join(repo.path, ".git", "objects", tip[:2], tip[2:]))
        with self.assertRaises(SystemExit) as raised:
            build.branch_base(repo.path)
        self.assertIn("git merge-base HEAD origin/main failed", str(raised.exception.code))


class StackedBranchBaseTests(TempCase):
    """feat/b, checked out, is cut from feat/a, which has two commits past main, and its notes name feat/a on a Base line."""

    def setUp(self):
        super().setUp()
        self.repo = init_repo(self.path("wt"))
        self.repo.git("checkout", "-q", "-b", "feat/a")
        self.repo.commit("a one")
        self.repo.commit("a two")
        self.repo.git("checkout", "-q", "-b", "feat/b")
        self.repo.commit("b one")
        write_file(paths.notes(self.repo.path), branch_notes(role="author", purpose=None, base="feat/a"))

    def test_the_merge_base_is_the_base_branchs_tip(self):
        self.assertEqual(build.branch_base(self.repo.path), self.repo.git("rev-parse", "feat/a"))

    def test_the_branchs_own_commits_leave_out_the_base_branchs(self):
        self.assertEqual([subject for _, subject in build.branch_commits(self.repo.path)], ["b one"])

    def test_a_commit_of_the_base_branch_is_named_as_on_it(self):
        older = self.repo.git("rev-parse", "feat/a~1")
        self.assertEqual(build.off_branch(self.repo.path, older), "it is on feat/a, older than this branch's base")

    def test_a_commit_on_main_is_named_as_on_it_once_a_squash_merged_base_is_rebased_away(self):
        self.repo.squash_merge("feat/a")
        self.repo.git("checkout", "-q", "feat/b")
        self.repo.git("rebase", "-q", "--onto", "origin/main", "feat/a")
        older = self.repo.git("rev-parse", "origin/main~1")
        self.assertEqual(build.off_branch(self.repo.path, older), "it is on the main branch, older than this branch's base")


class SupersededStepTests(TempCase):
    def setUp(self):
        super().setUp()
        self.repo = self.registered_repo("chain", with_origin=False)
        root = self.repo.path
        write_feature_md(root)
        first = record_id("decision", 10)
        second = record_id("decision", 11)
        self.third = record_id("decision", 13)
        old_other = record_id("decision", 14)
        self.new_other = record_id("decision", 15)
        discarded = record_id("decision", 16)
        write_record(root, 10, "decision", "First take", "superseded", f"superseded_by: {second}\n", "## Decision\n\nA.")
        write_record(root, 11, "decision", "Second take", "superseded", f"supersedes: {first}\nsuperseded_by: {self.third}\n", "## Decision\n\nB.")
        write_record(root, 13, "decision", "Third take", "active", f"supersedes: {second}\n", "## Decision\n\nC.")
        write_record(root, 14, "decision", "Old other", "superseded", f"superseded_by: {self.new_other}\n", "## Decision\n\nD.")
        write_record(root, 15, "decision", "New other", "active", f"supersedes: {old_other}\n", "## Decision\n\nE.")
        write_record(root, 16, "decision", "Gone", "discarded", "", "## Decision\n\nF.")
        self.plan = write_record(
            root,
            12,
            "plan",
            "Plan",
            body=f"1. Piece one, decision {first}. Done: when built.\n"
            f"2. Piece two, decision {old_other}. Done: when built.\n"
            f"3. Piece three, decision {discarded}. Done: when built.\n"
            f"4. Piece four, decision {self.third}. Done: when {self.new_other} is built.",
        )

    def plan_mark(self):
        return digest_head(self.repo, self.plan)

    def test_nothing_built_no_step_counts(self):
        self.assertTrue(self.plan_mark().endswith("; built: 0 of 4 steps)"))

    def test_a_chain_of_supersessions_counts_the_active_end_and_ignores_ids_after_done(self):
        self.repo.build_ok("built", self.third, "--commit", "HEAD")
        self.assertTrue(self.plan_mark().endswith("; built: 2 of 4 steps (1, 4))"))

    def test_a_discarded_record_has_no_successor_so_its_step_stays_unbuilt(self):
        self.repo.build_ok("built", self.third, "--commit", "HEAD")
        self.repo.build_ok("built", self.new_other, "--commit", "HEAD")
        self.assertTrue(self.plan_mark().endswith("; built: 3 of 4 steps (1, 2, 4))"))


class StartBuildingTests(TempCase):
    def test_a_brief_with_nothing_built_points_at_the_building_skill(self):
        repo = self.registered_repo("fresh")
        repo.git("checkout", "-q", "-b", "feat")
        write_feature_md(repo.path)
        brief = write_record(repo.path, 5, "brief", "Spec five", body=SPEC_BODY.format(a="Five one", b="Five two"))
        code, out = repo.status("--focus", "implementation")
        self.assertEqual(code, 0, out)
        self.assertIn(f"Start building {short_id(repo.path, brief)}: cut its requirements into handoffs and send the first (the building skill).", out)


class WhenAnotherBuilderLogsTheBriefTests(TempCase):
    def setUp(self):
        super().setUp()
        self.repo = self.registered_repo("fresh", with_origin=False)
        self.repo.git("checkout", "-q", "-b", "feat")
        write_feature_md(self.repo.path)
        self.brief = write_record(self.repo.path, 5, "brief", "Spec five", body=SPEC_BODY.format(a="Five one", b="Five two"))
        self.other = self.registered_repo("other", with_origin=False)
        os.makedirs(paths.ledger(self.other.path), exist_ok=True)
        rows = [("hub", self.repo.path), ("other", self.other.path)]
        write_workspace(self.repo.path, rows)
        write_workspace(self.other.path, rows, hub="hub")
        self.other.build_ok("add", "First piece", "--brief", self.brief, "--reqs", "1")

    def test_the_brief_is_not_offered_as_own_work_to_start(self):
        out = self.repo.status_ok()
        self.assertNotIn("Start building", out)

    def test_the_other_builders_progress_on_the_brief_is_shown(self):
        out = self.repo.status_ok()
        self.assertIn("- other: BRIEF-0000 Spec five: 0 of 2 requirements done", out)

    def test_the_first_step_points_at_the_worktree_the_building_happens_in(self):
        out = self.repo.status_ok()
        self.assertIn("\n1. The building happens in other; its next steps are in a status asked there.", out)

    def test_the_purpose_is_not_a_step(self):
        out = self.repo.status_ok()
        self.assertNotIn("Start the work the Purpose describes", out)


if __name__ == "__main__":
    unittest.main()
