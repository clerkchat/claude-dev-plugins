import os
import unittest

from helpers import (
    RunCase,
    TempCase,
    check_id,
    check_path,
    created,
    ledger_entry,
    milestone_id,
    pass_id,
    ref_id,
    record_path,
    records,
    run_files,
    run_ok,
    run_script,
    write_feature_md,
    write_file,
    write_record,
)
import lifecycle
import paths

link = records.load_script("link-latest.py")
pr_posted = records.load_script("pr-posted.py")

BRIEF_BODY = "## Requirements\n\n1. One.\n2. Two.\n"
FINDING = "- id: {n}\n  lens: tests\n  severity: minor\n  file: a.py\n  line: 1\n  title: Finding {n}\n"
CHECK = """# Design check: {brief} The brief

Checked 2026-11-17: {brief}.

- [ ] Q-1. Which store holds it?
  - Weight: settle-first
- [ ] Q-2. What is the name?
  - Weight: minor
"""
ONE_QUESTION_CHECK = "# Design check: {brief} The brief\n\nChecked 2026-11-17: {brief}.\n\n- [ ] Q-1. Which store holds it?\n"
SETTLED_CHECK = "# Design check: {brief} The brief\n\nChecked 2026-11-17: {brief}.\n\n- [x] Q-1. Which store holds it?\n"


class NoFeatureTests(TempCase):
    def test_prints_nothing_and_exits_zero(self):
        repo = self.registered_repo("work")
        self.assertEqual(run_script("lifecycle", repo.path), (0, ""))


class LifecycleCase(RunCase):
    def setUp(self):
        super().setUp()
        self.repo = self.registered_repo("work")
        self.repo.git("checkout", "-q", "-b", "feat")
        write_feature_md(self.repo.path)
        self.brief = write_record(self.repo.path, 5, "brief", "The brief", body=BRIEF_BODY)

    def strip(self):
        return lifecycle.strip(self.repo.path)

    def handoff(self, reqs="1", title="Wire it"):
        return self.repo.logged("add", title, "--brief", self.brief, "--reqs", reqs)

    def landed(self, reqs="1"):
        entry = self.handoff(reqs)
        self.repo.build_ok("done", entry, "--commit", self.repo.commit("feat: wire it"))
        return entry

    def write_check(self, text=CHECK):
        write_file(check_path(self.repo.path, check_id(self.brief, 1)), text.format(brief=self.brief))

    def pass_entry(self, n, status, check=""):
        return f"- [ ] {pass_id(n)}. tests on {self.brief}\n  - Piece: {self.brief}\n  - Status: {status}\n  - Created: {created(n)}\n" + (
            f"  - Check: {check}\n" if check else ""
        )

    def write_passes(self, *entries):
        write_file(paths.passes(self.repo.path), "".join(entries))

    def write_run(self, label, queued=0, unmarked=0, previous=None):
        """A run with findings in Fix before merging: queued ones marked fix, then unmarked ones."""
        self.run_dir = paths.run(self.repo.path, label)
        found = range(1, queued + unmarked + 1)
        self.write_merged(*(FINDING.format(n=n) for n in found))
        self.write_numbers({n: "fix" for n in found})
        self.write_instructions({n: ("fix", "") for n in found if n <= queued})
        self.write_target("branch", self.repo.git("rev-parse", "main"), self.repo.git("rev-parse", "HEAD"))
        if previous:
            self.write("reconcile/previous.txt", previous + "\n")

    def review(self, label, queued=0, unmarked=0, previous=None):
        self.write_run(label, queued, unmarked, previous)
        link.link_latest(self.repo.path, self.run_dir)

    def milestone(self, *where):
        return self.repo.logged("milestone", *where, "--passes", "prep")


class StageSignsTests(LifecycleCase):
    def test_records_alone_show_design_and_no_placeholder_for_later_stages(self):
        self.assertEqual(self.strip(), "test · design ✓")

    def test_a_feature_with_no_records_shows_only_its_name(self):
        os.remove(record_path(self.repo.path, self.brief))
        self.assertEqual(self.strip(), "test")

    def test_build_appears_once_a_handoff_is_logged(self):
        self.handoff()
        self.assertEqual(self.strip(), "test · design ✓ · build 0/2")

    def test_passes_appear_once_a_pass_is_logged(self):
        self.write_passes(self.pass_entry(1, "open"))
        self.assertEqual(self.strip(), "test · design ✓ · passes 0/1 checked")

    def test_an_abandoned_pass_is_no_sign(self):
        self.write_passes(self.pass_entry(1, "abandoned"))
        self.assertEqual(self.strip(), "test · design ✓")

    def test_review_appears_once_latest_names_a_merged_run(self):
        self.review("r1")
        self.assertEqual(self.strip(), "test · design ✓ · review ✓")

    def test_a_run_without_its_target_is_no_sign(self):
        self.review("r1")
        os.remove(os.path.join(self.run_dir, "target.txt"))
        self.assertEqual(self.strip(), "test · design ✓")

    def test_pr_appears_once_a_draft_exists(self):
        write_file(paths.pr_description(self.repo.path), "# The change\n")
        self.assertEqual(self.strip(), "test · design ✓ · PR drafted")


class DesignTests(LifecycleCase):
    def test_a_settled_check_shows_design_done(self):
        self.write_check(SETTLED_CHECK)
        self.assertEqual(self.strip(), "test · design ✓")

    def test_open_questions_name_the_settle_first_ones(self):
        self.write_check()
        self.assertEqual(self.strip(), "test · design · 2 questions open (1 settle-first)")

    def test_one_open_question_is_singular(self):
        self.write_check(ONE_QUESTION_CHECK)
        self.assertEqual(self.strip(), "test · design · 1 question open")

    def test_open_questions_ride_on_the_current_stage(self):
        self.write_check()
        self.handoff()
        self.assertEqual(self.strip(), "test · design · build 0/2 · 2 design questions open (1 settle-first)")


class BuildTests(LifecycleCase):
    def test_counts_requirements_done_over_counted(self):
        self.landed()
        self.assertEqual(self.strip(), "test · design ✓ · build 1/2")

    def test_a_requirement_the_brief_does_not_list_is_not_counted(self):
        self.landed("1,2,3")
        self.assertEqual(self.strip(), "test · design ✓ · build ✓ 2/2")

    def test_a_handoff_still_open_keeps_build_from_done(self):
        self.landed("1,2")
        self.handoff("1", "Wire it too")
        self.assertEqual(self.strip(), "test · design ✓ · build 2/2")

    def test_every_requirement_done_shows_build_done(self):
        self.landed("1,2")
        self.assertEqual(self.strip(), "test · design ✓ · build ✓ 2/2")

    def test_a_stopped_handoff_rides_after_the_build_segment(self):
        entry = self.handoff()
        self.repo.build_ok("stop", entry, "--question", "Which store?")
        self.assertEqual(self.strip(), "test · design ✓ · build 0/2 · 1 handoff stopped")

    def test_handoffs_stopped_are_counted_in_the_plural(self):
        entries = [self.handoff("1", title) for title in ("Wire it", "Wire it too")]
        for entry in entries:
            self.repo.build_ok("stop", entry, "--question", "Which store?")
        self.assertEqual(self.strip(), "test · design ✓ · build 0/2 · 2 handoffs stopped")

    def test_an_unreadable_log_shows_a_question_mark_and_exits_zero(self):
        write_file(paths.build_log(self.repo.path), "- junk\n")
        self.assertEqual(run_script("lifecycle", self.repo.path), (0, "test · design ✓ · build ?"))


class MilestoneTests(LifecycleCase):
    def test_a_milestone_under_way_names_its_plan_step(self):
        plan = write_record(
            self.repo.path,
            4,
            "plan",
            "The plan",
            body=f"1. Step one, brief {self.brief}. Done: when it runs.\n2. Step two, brief {self.brief}. Done: when it reads.\n",
        )
        self.milestone("--step", ref_id(plan, 2))
        self.assertEqual(self.strip(), "test · design ✓ · build (milestone 2)")

    def test_a_milestone_without_a_plan_is_named_by_its_piece(self):
        self.milestone("--brief", self.brief, "--piece", "Export job")
        self.assertEqual(self.strip(), "test · design ✓ · build (milestone Export job)")

    def test_of_two_milestones_under_way_the_one_made_last_is_named(self):
        fields = {"Brief": self.brief, "Passes": "prep"}
        write_file(
            paths.build_log(self.repo.path),
            ledger_entry(milestone_id("0000000"), "Made last", 2, **fields) + ledger_entry(milestone_id("zzzzzzz"), "Made first", 1, **fields),
        )
        self.assertEqual(self.strip(), "test · design ✓ · build (milestone Made last)")

    def test_a_milestone_whose_passes_are_through_is_named_until_its_subsumption_review(self):
        milestone = self.milestone("--brief", self.brief, "--piece", "Export job")
        self.repo.build_ok("skip", milestone, "prep", "--why", "nothing to reshape")
        self.assertEqual(self.strip(), "test · design ✓ · build (milestone Export job)")

    def test_a_milestone_whose_subsumption_review_is_recorded_is_not_named(self):
        milestone = self.milestone("--brief", self.brief, "--piece", "Export job")
        self.repo.build_ok("skip", milestone, "prep", "--why", "nothing to reshape")
        self.repo.build_ok("subsumption", milestone, "--kept", "0", "--removed", "0", "--simplified", "0")
        self.assertEqual(self.strip(), "test · design ✓ · build ✓")

    def test_its_passes_are_left_out_of_the_passes_segment(self):
        self.milestone("--brief", self.brief, "--piece", "Export job")
        self.write_passes(self.pass_entry(1, "open"))
        self.assertEqual(self.strip(), "test · design ✓ · build (milestone Export job)")

    def test_a_broken_pass_log_leaves_the_build_readable(self):
        self.milestone("--brief", self.brief, "--piece", "Export job")
        self.write_passes("- junk\n")
        self.assertEqual(self.strip(), "test · design ✓ · build (milestone Export job) · passes ?")


class TwoWorktreesTests(LifecycleCase):
    def setUp(self):
        super().setUp()
        self.web = self.registered_repo("web", with_origin=False)
        self.web.git("checkout", "-q", "-b", "feat-web")
        self.web_brief = write_record(self.repo.path, 6, "brief", "The web brief", extra="repo: web\n", body=BRIEF_BODY)
        table = f"| Repo | Worktree |\n| --- | --- |\n| work | {self.repo.path} |\n| web | {self.web.path} |\n"
        write_file(paths.workspace(self.repo.path), table)
        write_file(paths.workspace(self.web.path), "Hub: work\n\n" + table)

    def test_the_build_count_sums_both_worktrees(self):
        self.landed()
        entry = self.web.logged("add", "Render it", "--brief", self.web_brief, "--reqs", "1")
        self.web.build_ok("done", entry, "--commit", self.web.commit("feat: render it"))
        self.assertEqual(self.strip(), "test · design ✓ · build 2/4")

    def test_a_brief_logged_in_both_worktrees_is_counted_once(self):
        self.landed("1")
        entry = self.web.logged("add", "Wire it too", "--brief", self.brief, "--reqs", "1,2")
        self.web.build_ok("done", entry, "--commit", self.web.commit("feat: wire it too"))
        self.assertEqual(self.strip(), "test · design ✓ · build ✓ 2/2")

    def test_an_unreadable_build_log_in_the_other_worktree_shows_a_question_mark(self):
        write_file(paths.build_log(self.web.path), "- junk\n")
        self.assertEqual(self.strip(), "test · design ✓ · build ?")

    def test_an_unreadable_pass_log_in_the_other_worktree_shows_a_question_mark(self):
        write_file(paths.passes(self.web.path), "- junk\n")
        self.assertEqual(self.strip(), "test · design ✓ · passes ?")

    def test_a_run_label_from_a_worktree_that_is_not_the_hub_reads_the_hubs_latest(self):
        self.review("r2", queued=1)
        self.assertEqual(lifecycle.strip(self.web.path, "no-such-run"), "test · design ✓ · review · 1 open")


class WorkspaceFileOnlyTests(LifecycleCase):
    def test_a_worktree_found_only_through_its_own_workspace_file_is_summed(self):
        other = self.path("other")
        self.repo.git("worktree", "add", "-q", "-b", "feat-other", other)
        write_file(paths.workspace(other), f"Hub: {self.repo.path}\n")
        other_brief = write_record(self.repo.path, 6, "brief", "The other brief", body=BRIEF_BODY)
        self.landed()
        run_ok("build", "add", other, "Render it", "--brief", other_brief, "--reqs", "1")
        self.assertEqual(self.strip(), "test · design ✓ · build 1/4")


class WhenAnotherWorktreeOfThisRepositoryCannotBeNamedTests(LifecycleCase):
    def setUp(self):
        super().setUp()
        other = self.path("other")
        self.repo.git("worktree", "add", "-q", "-b", "feat-other", other)
        write_file(paths.workspace(other), f"Hub: {self.repo.path}\n")
        self.unconfigure()
        self.configure()

    def test_exits_zero_with_build_and_passes_unknown(self):
        self.assertEqual(run_script("lifecycle", self.repo.path), (0, "test · design ✓ · build ? · passes ?"))


class PassesTests(LifecycleCase):
    def test_counts_checked_passes_over_those_not_abandoned(self):
        self.write_passes(self.pass_entry(1, "open"), self.pass_entry(2, "checked", check="pass-2; ran tests; tests 0"), self.pass_entry(3, "abandoned"))
        self.assertEqual(self.strip(), "test · design ✓ · passes 1/2 checked")

    def test_every_pass_checked_and_clean_shows_passes_done(self):
        self.write_passes(self.pass_entry(1, "checked", check="pass-1; ran tests; tests 0"))
        self.assertEqual(self.strip(), "test · design ✓ · passes ✓ 1/1 checked")

    def test_adds_the_open_findings_of_the_checked_runs(self):
        self.write_run("pass-1", unmarked=2)
        self.write_passes(self.pass_entry(1, "checked", check="pass-1; ran tests; tests 2"))
        self.assertEqual(self.strip(), "test · design ✓ · passes 1/1 checked · 2 open")

    def test_a_pass_that_ended_with_no_commits_is_no_sign(self):
        self.write_passes(self.pass_entry(1, "ended") + "  - Note: no commits\n")
        self.assertEqual(self.strip(), "test · design ✓")

    def test_an_unreadable_log_shows_a_question_mark(self):
        self.write_passes("- junk\n")
        self.assertEqual(self.strip(), "test · design ✓ · passes ?")


class ReviewTests(LifecycleCase):
    def test_one_round_counts_open_findings_and_those_to_triage(self):
        self.review("r1", queued=3, unmarked=3)
        self.assertEqual(self.strip(), "test · design ✓ · review · 6 open (3 to triage)")

    def test_a_chained_run_is_the_next_round_with_an_arrow_from_the_last(self):
        self.write_run("r1", queued=6)
        self.review("r2", queued=2, previous="r1")
        self.assertEqual(self.strip(), "test · design ✓ · review round 2 · 6 → 2 open")

    def test_a_round_not_below_the_last_is_not_converging(self):
        self.write_run("r1", queued=4)
        self.review("r2", queued=4, previous="r1")
        self.assertEqual(self.strip(), "test · design ✓ · review round 2 · 4 → 4 open, not converging")

    def test_a_round_with_nothing_left_open_shows_review_done(self):
        self.write_run("r1", queued=4)
        self.review("r2", previous="r1")
        self.assertEqual(self.strip(), "test · design ✓ · review ✓ round 2 · 4 → 0 open")

    def test_a_run_named_by_label_is_read_in_place_of_latest(self):
        self.write_run("r1", queued=3)
        self.assertEqual(lifecycle.strip(self.repo.path, "r1"), "test · design ✓ · review · 3 open")

    def test_the_command_takes_the_run_label(self):
        self.write_run("r1", queued=3)
        self.assertEqual(run_script("lifecycle", self.repo.path, "--run", "r1"), (0, "test · design ✓ · review · 3 open"))

    def test_a_run_not_chained_is_a_round_of_its_own(self):
        self.write_run("r1", queued=6)
        self.review("r2", queued=2)
        self.assertEqual(self.strip(), "test · design ✓ · review · 2 open")

    def test_an_unreadable_merged_report_shows_a_question_mark(self):
        self.review("r1", queued=1)
        with open(os.path.join(self.run_dir, "merged.md"), "wb") as f:
            f.write(b"\xff\xfe")
        self.assertEqual(self.strip(), "test · design ✓ · review ?")

    def test_an_unreadable_report_in_the_chain_shows_a_question_mark(self):
        self.write_run("r1", queued=1)
        with open(os.path.join(self.run_dir, "merged.md"), "wb") as f:
            f.write(b"\xff\xfe")
        self.review("r2", queued=1, previous="r1")
        self.assertEqual(self.strip(), "test · design ✓ · review ?")

    def test_a_chain_that_loops_stops_at_the_first_repeat(self):
        self.write_run("r1", queued=2)
        self.review("r2", queued=1, previous="r2")
        self.assertEqual(self.strip(), "test · design ✓ · review · 1 open")

    def test_a_chain_whose_earlier_run_was_deleted_stops_there(self):
        self.review("r2", queued=1, previous="r1")
        self.assertEqual(self.strip(), "test · design ✓ · review · 1 open")


class PullRequestTests(LifecycleCase):
    def setUp(self):
        super().setUp()
        self.repo.commit("feat: the change")
        write_file(paths.pr_description(self.repo.path), "# The change\n")

    def test_a_posted_pull_request_says_posted(self):
        pr_posted.record(self.repo.path, 42, "https://github.com/clerk/api/pull/42")
        self.assertEqual(self.strip(), "test · design ✓ · PR posted")

    def test_imported_approvals_say_approved(self):
        self.review("r1")
        run_files.write_approvals(self.run_dir, {7: {"author": "bob", "date": "2026-11-17"}})
        self.assertEqual(self.strip(), "test · design ✓ · review ✓ · PR approved")

    def test_approvals_outrank_a_posted_pull_request(self):
        self.review("r1")
        pr_posted.record(self.repo.path, 42, "https://github.com/clerk/api/pull/42")
        run_files.write_approvals(self.run_dir, {7: {"author": "bob", "date": "2026-11-17"}})
        self.assertEqual(self.strip(), "test · design ✓ · review ✓ · PR approved")

    def test_unreadable_approvals_show_a_question_mark(self):
        self.review("r1")
        path = run_files.approvals_path(self.run_dir)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(b"\xff\xfe")
        self.assertEqual(self.strip(), "test · design ✓ · review ✓ · PR ?")

    def test_a_posted_pull_request_outranks_a_draft(self):
        pr_posted.record(self.repo.path, 42, "https://github.com/clerk/api/pull/42")
        self.assertEqual(self.strip(), "test · design ✓ · PR posted")


class StatusFirstLineTests(LifecycleCase):
    def setUp(self):
        super().setUp()
        self.handoff()

    def test_every_view_starts_with_the_strip(self):
        for view in (
            (),
            ("--map",),
            ("--focus", "design"),
            ("--focus", "implementation"),
            ("--focus", "review"),
            ("--focus", "blockers"),
            ("--area", self.brief),
        ):
            with self.subTest(view=view):
                code, out = self.repo.status(*view)
                self.assertEqual((code, out.splitlines()[0]), (0, "test · design ✓ · build 0/2"))


if __name__ == "__main__":
    unittest.main()
