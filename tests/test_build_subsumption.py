import os
import unittest

from helpers import TempCase, ledger_entry, milestone_id, printed_id, write_feature_md, write_file, write_log, write_record
import build
import paths
import run_files

BRIEF_BODY = "## Requirements\n\n1. One.\n2. Two.\n"
NO_VERDICTS = ("--kept", "0", "--removed", "0", "--simplified", "0")
DEFENSE = "retry guard at src/job.py:40"
KEPT = f"{DEFENSE}: convergence test failed"


def commit_lines(repo, lines_by_file, subject="feat: grow"):
    """Commit each file holding the given number of lines."""
    for name, count in lines_by_file.items():
        write_file(os.path.join(repo.path, name), "".join(f"line {number}\n" for number in range(count)))
        repo.git("add", name)
    repo.git("commit", "-qm", subject)


def merge_main(repo, start):
    """Merge a commit made on a branch off start into the current branch."""
    branch = repo.git("rev-parse", "--abbrev-ref", "HEAD")
    repo.git("checkout", "-q", "-b", "other", start)
    commit_lines(repo, {"src/other.py": 300}, "feat: someone else's work")
    repo.git("checkout", "-q", branch)
    repo.commit("feat: inside the milestone")
    repo.git("merge", "-q", "--no-ff", "-m", "merge other", "other")


class RepoCase(TempCase):
    def setUp(self):
        super().setUp()
        self.repo = self.registered_repo("work", "api")
        self.repo.git("checkout", "-q", "-b", "feat")
        write_feature_md(self.repo.path)
        self.brief = write_record(self.repo.path, 5, "brief", "The brief", body=BRIEF_BODY)
        self.repo.commit("feat: before the milestone")


class MilestoneCase(RepoCase):
    def setUp(self):
        super().setUp()
        self.start = self.repo.head()
        self.mid = self.repo.logged("milestone", "--brief", self.brief, "--piece", "Export job", "--passes", "prep")

    def passes_through(self):
        self.repo.build_ok("skip", self.mid, "prep", "--why", "nothing to reshape")

    def milestones(self):
        return self.repo.build_ok("milestones")


class MilestoneStartTests(MilestoneCase):
    def test_records_the_commit_it_was_planned_at(self):
        self.assertEqual(self.repo.field(self.mid, "Start"), self.start)


class MilestoneRequiredPassesTests(RepoCase):
    def test_a_trailing_comma_in_required_stores_a_clean_list(self):
        mid = self.repo.logged("milestone", "--brief", self.brief, "--piece", "Export job", "--passes", "prep,security", "--required", "security,")
        self.assertEqual(self.repo.field(mid, "Required"), "security")


class RangeTests(MilestoneCase):
    def test_prints_the_start_to_head(self):
        self.repo.commit("feat: inside the milestone")
        self.assertEqual(self.repo.build_ok("range", self.mid), f"{self.start}..HEAD")

    def test_refuses_once_head_no_longer_reaches_the_start(self):
        self.repo.git("reset", "-q", "--hard", "HEAD~1")
        self.assertIn(f"{self.start} of {self.mid} is not an ancestor of HEAD", self.repo.build("range", self.mid)[1])

    def test_refuses_a_handoff(self):
        handoff = self.repo.logged("add", "Wire it", "--brief", self.brief, "--reqs", "1")
        self.assertIn(f"{handoff} is a handoff, not a milestone", self.repo.build("range", handoff)[1])

    def test_refuses_once_main_is_merged_into_the_branch(self):
        merge_main(self.repo, self.start)
        self.assertIn("is followed by a merge of other commits", self.repo.build("range", self.mid)[1])

    def test_names_the_range_after_a_merge_of_commits_the_start_reaches(self):
        self.repo.git("branch", "side")
        self.repo.commit("feat: inside the milestone")
        self.repo.git("merge", "-q", "--no-ff", "-m", "merge side", "side")
        self.assertEqual(self.repo.build_ok("range", self.mid), f"{self.start}..HEAD")


class SubsumptionTests(MilestoneCase):
    def test_records_the_verdict_counts_on_the_milestone(self):
        self.repo.record_subsumption(self.mid, kept=2, removed=1)
        self.assertEqual(self.repo.field(self.mid, "Subsumption"), "2 kept, 1 removed, 0 simplified")

    def test_refuses_a_handoff(self):
        handoff = self.repo.logged("add", "Wire it", "--brief", self.brief, "--reqs", "1")
        self.assertIn(f"{handoff} is a handoff, not a milestone", self.repo.build("subsumption", handoff, *NO_VERDICTS)[1])

    def test_recording_again_replaces_the_counts(self):
        self.repo.record_subsumption(self.mid, kept=2, removed=1)
        self.repo.record_subsumption(self.mid, kept=3, simplified=1)
        self.assertEqual(self.repo.field(self.mid, "Subsumption"), "3 kept, 0 removed, 1 simplified")


class KeptDefenseTests(MilestoneCase):
    def keep(self):
        return self.repo.build_ok("keep", self.mid, DEFENSE, "--why", "convergence test failed")

    def kept(self):
        return self.repo.build_ok("kept", self.mid)

    def test_lists_none_before_one_is_kept(self):
        self.assertEqual(self.kept(), "none kept")

    def test_lists_a_kept_defense_with_its_reason(self):
        self.keep()
        self.assertEqual(self.kept(), KEPT)

    def test_keeping_it_again_lists_it_once(self):
        self.keep()
        self.keep()
        self.assertEqual(self.kept(), KEPT)


class FixRangeTests(RepoCase):
    def setUp(self):
        super().setUp()
        self.range = f"{self.repo.head()}..HEAD"
        self.repo.commit("fix: harden the job")

    def keep(self):
        return printed_id(self.repo.build_ok("keep", self.range, DEFENSE, "--why", "convergence test failed")).rstrip(":")

    def test_kept_lists_none_for_a_range_never_reviewed(self):
        self.assertEqual(self.repo.build_ok("kept", self.range), "none kept")

    def test_kept_lists_what_keep_recorded_over_the_range(self):
        self.keep()
        self.assertEqual(self.repo.build_ok("kept", self.range), KEPT)

    def test_keep_and_the_recorded_result_share_one_entry(self):
        entry = self.keep()
        self.assertEqual(printed_id(self.repo.record_subsumption(self.range)).rstrip(":"), entry)

    def test_the_recorded_result_holds_the_ranges_end(self):
        entry = printed_id(self.repo.record_subsumption(self.range)).rstrip(":")
        self.assertEqual(self.repo.field(entry, "End"), self.repo.head())

    def test_its_entry_is_not_listed_as_a_handoff(self):
        self.keep()
        self.assertNotIn(build.FIX_REVIEW_TITLE, self.repo.build_ok("list"))


class WhileAPassIsNotThroughTests(MilestoneCase):
    def test_asks_for_the_pass_not_the_subsumption_review(self):
        self.assertNotIn("subsumption review.", self.milestones())


class WhenEveryPassIsThroughTests(MilestoneCase):
    def setUp(self):
        super().setUp()
        self.passes_through()

    def test_the_milestone_waits_on_the_subsumption_review(self):
        self.assertIn(f"{self.mid} Export job: run the subsumption review.", self.milestones())

    def test_the_milestone_is_in_progress(self):
        self.assertIn("): in progress", self.milestones())

    def test_once_recorded_the_milestone_is_complete(self):
        self.repo.record_subsumption(self.mid)
        self.assertIn("): complete", self.milestones())

    def test_once_recorded_its_row_shows_the_counts(self):
        self.repo.record_subsumption(self.mid)
        self.assertIn("subsumption review: 0 kept, 0 removed, 0 simplified", self.milestones())


class WhenAMilestoneHasNoStartTests(RepoCase):
    def setUp(self):
        super().setUp()
        self.mid = milestone_id("0000001")
        write_log(self.repo.path, ledger_entry(self.mid, "Old job", 1, Brief=self.brief, Passes="prep", Skipped="prep: nothing to reshape"))

    def test_range_refuses_it(self):
        self.assertIn(f"{self.mid} has no Start", self.repo.build("range", self.mid)[1])

    def test_it_is_complete_once_its_passes_are_through(self):
        self.assertIn(f"({self.brief}): complete", self.repo.build_ok("milestones"))

    def test_it_is_not_asked_for_a_subsumption_review(self):
        self.assertNotIn("subsumption", self.repo.build_ok("milestones"))


class MilestoneGrowthTests(MilestoneCase):
    def test_its_line_shows_the_two_line_counts_and_their_ratio(self):
        commit_lines(self.repo, {"tests/test_job.py": 30, "src/job.py": 10})
        self.assertIn("; tests +30, code +10, 3.0x): in progress", self.milestones())

    def test_gives_no_next_step(self):
        commit_lines(self.repo, {"tests/test_job.py": 900, "src/job.py": 10})
        self.assertNotIn("tests grew", self.milestones())

    def test_a_milestone_with_no_commits_shows_no_counts(self):
        self.assertNotIn("tests +", self.milestones())


class GrowthTests(RepoCase):
    def setUp(self):
        super().setUp()
        self.start = self.repo.head()

    def test_counts_net_test_and_code_lines(self):
        commit_lines(self.repo, {"tests/test_job.py": 30, "src/job.py": 10})
        self.assertEqual(build.growth(self.repo.path, self.start), build.Growth(30, 10))

    def test_removed_lines_count_against_the_added(self):
        commit_lines(self.repo, {"src/job.py": 10})
        commit_lines(self.repo, {"src/job.py": 4})
        self.assertEqual(build.growth(self.repo.path, self.start).code, 4)

    def test_a_range_of_only_deleted_lines_counts_negative(self):
        commit_lines(self.repo, {"src/job.py": 10})
        start = self.repo.head()
        self.repo.git("rm", "-q", "src/job.py")
        self.repo.git("commit", "-qm", "refactor: drop the job")
        self.assertEqual(build.growth(self.repo.path, start), build.Growth(0, -10))

    def test_a_binary_file_counts_no_lines(self):
        with open(os.path.join(self.repo.path, "logo.png"), "wb") as f:
            f.write(b"\x89PNG\x00\x01\x02\n\x00")
        self.repo.git("add", "logo.png")
        self.repo.git("commit", "-qm", "feat: add a logo")
        self.assertEqual(build.growth(self.repo.path, self.start), build.Growth(0, 0))

    def test_a_pure_rename_counts_no_lines(self):
        commit_lines(self.repo, {"src/job.py": 10})
        start = self.repo.head()
        self.repo.git("mv", "src/job.py", "src/task.py")
        self.repo.git("commit", "-qm", "refactor: rename the job")
        self.assertEqual(build.growth(self.repo.path, start), build.Growth(0, 0))

    def test_counts_lines_when_git_is_configured_to_print_no_diff_prefixes(self):
        self.repo.git("config", "diff.noprefix", "true")
        commit_lines(self.repo, {"tests/test_job.py": 30, "src/job.py": 10})
        self.assertEqual(build.growth(self.repo.path, self.start), build.Growth(30, 10))

    def test_counts_a_shared_test_helper_as_a_test(self):
        commit_lines(self.repo, {"tests/helpers.py": 30})
        self.assertEqual(build.growth(self.repo.path, self.start), build.Growth(30, 0))

    def test_leaves_out_a_file_the_default_exclusions_drop(self):
        commit_lines(self.repo, {"src/job.py": 10, "yarn.lock": 50})
        self.assertEqual(build.growth(self.repo.path, self.start).code, 10)


class GrowthThresholdTests(unittest.TestCase):
    def test_calls_for_a_review_at_both_numbers(self):
        self.assertTrue(build.Growth(500, 200).calls_for_review)

    def test_not_below_the_ratio(self):
        self.assertFalse(build.Growth(499, 200).calls_for_review)

    def test_not_below_the_test_lines(self):
        self.assertFalse(build.Growth(199, 10).calls_for_review)

    def test_calls_for_a_review_with_no_net_code_lines(self):
        self.assertTrue(build.Growth(200, 0).calls_for_review)

    def test_reads_as_the_two_counts_and_their_ratio(self):
        self.assertEqual(str(build.Growth(640, 210)), "tests +640, code +210, 3.0x")

    def test_reads_without_a_ratio_when_there_are_no_net_code_lines(self):
        self.assertEqual(str(build.Growth(640, 0)), "tests +640, code +0")


class TestFileTests(unittest.TestCase):
    def setUp(self):
        self.terms = build.test_file_terms()

    def test_matches_test_files_by_the_routing_row(self):
        for path in (
            "tests/test_build.py",
            "tests/helpers.py",
            "tests/unit/test_a.py",
            "conftest.py",
            "pkg/server_test.py",
            "plugins/x/tests/test_a.py",
            "pkg/server_test.go",
            "src/test/java/AppTest.java",
            "web/a.test.ts",
            "web/__tests__/a.js",
        ):
            with self.subTest(path=path):
                self.assertTrue(build.is_test_file(path, self.terms))

    def test_does_not_match_code(self):
        for path in ("src/job.py", "plugins/clerk-dev/scripts/build.py", "pkg/server.go"):
            with self.subTest(path=path):
                self.assertFalse(build.is_test_file(path, self.terms))


class ReviewFixGrowthCase(RepoCase):
    def setUp(self):
        super().setUp()
        self.reviewed = self.repo.head()
        self.run = paths.latest(self.repo.path)
        self.fixed = {}
        write_file(os.path.join(self.run, "merged.md"), "")
        write_file(os.path.join(self.run, "target.txt"), f"branch\n{self.repo.git('rev-parse', 'main')}\n{self.repo.git('rev-parse', 'HEAD')}\n")

    def fix(self, lines_by_file, subject="fix: harden the job"):
        """Commit the lines as the fix of a finding of the review."""
        commit_lines(self.repo, lines_by_file, subject)
        self.fixed[str(len(self.fixed) + 1)] = {"status": "fixed", "ref": self.repo.head(), "date": ""}
        run_files.write_status(self.run, self.fixed)

    def step(self, start):
        return f"Review fixes since {start}: tests grew by 250 lines and code by 50; run a subsumption review over {start}..HEAD."

    def review(self):
        return self.repo.status_ok("--focus", "review")


class ReviewFixGrowthTests(ReviewFixGrowthCase):
    def test_status_suggests_a_subsumption_review_over_the_fix_commits(self):
        self.fix({"tests/test_job.py": 250, "src/job.py": 50})
        self.assertIn(self.step(self.reviewed), self.review())

    def test_status_counts_only_the_fix_commits(self):
        commit_lines(self.repo, {"tests/test_next.py": 300, "src/next.py": 50}, "feat: the next milestone")
        self.fix({"tests/test_job.py": 250, "src/job.py": 50})
        self.assertIn(self.step(self.reviewed), self.review())

    def test_status_suggests_nothing_when_only_other_commits_grow(self):
        commit_lines(self.repo, {"tests/test_next.py": 250, "src/next.py": 50}, "feat: the next milestone")
        self.assertNotIn("subsumption review", self.review())

    def test_status_suggests_nothing_when_the_reviewed_head_is_not_an_ancestor(self):
        commit_lines(self.repo, {"src/job.py": 1}, "fix: a first try")
        abandoned = self.repo.head()
        self.repo.git("reset", "-q", "--hard", "HEAD~1")
        self.fix({"tests/test_job.py": 250, "src/job.py": 50}, "fix: harden the job again")
        write_file(os.path.join(self.run, "target.txt"), f"branch\n{self.repo.git('rev-parse', 'main')}\n{abandoned}\n")
        self.assertNotIn("subsumption review", self.review())

    def test_status_suggests_nothing_after_main_is_merged_in(self):
        merge_main(self.repo, self.reviewed)
        self.fix({"tests/test_job.py": 250, "src/job.py": 50})
        self.assertNotIn("subsumption review", self.review())

    def test_status_suggests_nothing_below_the_numbers(self):
        self.fix({"tests/test_job.py": 150, "src/job.py": 50})
        self.assertNotIn("subsumption review", self.review())


class WhenTheReviewOverTheFixesIsRecordedTests(ReviewFixGrowthCase):
    def setUp(self):
        super().setUp()
        self.fix({"tests/test_job.py": 250, "src/job.py": 50})
        self.end = self.repo.head()
        self.repo.record_subsumption(f"{self.reviewed}..HEAD")

    def test_status_no_longer_suggests_it(self):
        self.assertNotIn("subsumption review", self.review())

    def test_status_suggests_it_again_for_the_fixes_after_its_end(self):
        self.fix({"tests/test_more.py": 250, "src/more.py": 50})
        self.assertIn(self.step(self.end), self.review())


if __name__ == "__main__":
    unittest.main()
