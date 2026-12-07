import os
import unittest

from helpers import RunCase, add_followup, add_idea, run_ok, write_feature_md, write_record
import paths

DRAFT_STEP = '"draft the PR description"'
PURPOSE_LEAD = "**Purpose:** the widget."
REVIEW_STEP = "Run a review"
START_BUILDING_STEP = "Start building"


class DraftStepCase(RunCase):
    def setUp(self):
        super().setUp()
        self.repo = self.registered_repo("work")
        self.repo.git("checkout", "-q", "-b", "feat")
        self.repo.commit("feat: the change")
        self.run_dir = paths.latest(self.repo.path)

    def write_run(self):
        self.write("merged.md", "")
        self.write_target("branch", self.repo.git("rev-parse", "main"), self.repo.git("rev-parse", "HEAD"))

    def write_final(self, verdict):
        self.write("final-review-report.md", f"# Final review: {verdict}\n\nWhole branch.\n")

    def write_purpose(self):
        os.makedirs(paths.clerk_dev(self.repo.path), exist_ok=True)
        with open(paths.notes(self.repo.path), "w") as f:
            f.write("# Branch notes\n\n## Purpose\nDrafted today.\n\nWhat this branch builds: the widget.\n")

    def full_status(self, *args):
        code, out = self.repo.status(*args)
        self.assertEqual(code, 0, out)
        return out

    def next_steps(self, *args):
        return self.full_status(*args).split("**Next:**", 1)[1]


class DraftStepTests(DraftStepCase):
    def test_a_branch_never_reviewed_is_offered_a_review_not_the_draft(self):
        steps = self.next_steps()
        self.assertIn("Run a review", steps)
        self.assertNotIn(DRAFT_STEP, steps)

    def test_a_review_without_a_final_pass_is_not_offered_the_draft(self):
        self.write_run()
        self.assertNotIn(DRAFT_STEP, self.next_steps())

    def test_a_passed_final_pass_with_triage_done_is_offered_the_draft(self):
        self.write_run()
        self.write_final("PASSED")
        self.assertIn(DRAFT_STEP, self.next_steps())

    def test_a_final_pass_that_did_not_pass_is_not_offered_the_draft(self):
        self.write_run()
        self.write_final("NOT PASSED: 1 still open in Fix before merging")
        self.assertNotIn(DRAFT_STEP, self.next_steps())

    def test_a_review_after_the_passed_final_pass_withholds_the_draft(self):
        self.write_run()
        self.write_final("PASSED")
        later = os.path.getmtime(os.path.join(self.run_dir, "final-review-report.md")) + 60
        os.utime(os.path.join(self.run_dir, "target.txt"), (later, later))
        self.assertNotIn(DRAFT_STEP, self.next_steps())

    def test_a_detached_head_withholds_the_draft(self):
        self.write_run()
        self.write_final("PASSED")
        self.repo.git("checkout", "-q", "--detach")
        self.assertNotIn(DRAFT_STEP, self.next_steps())

    def test_commits_after_the_passed_final_pass_withhold_the_draft(self):
        self.write_run()
        self.write_final("PASSED")
        self.repo.commit("feat: more after the final pass")
        steps = self.next_steps()
        self.assertIn("unreviewed commit", steps)
        self.assertNotIn(DRAFT_STEP, steps)

    def test_a_branch_main_already_holds_is_fresh_while_origin_lags(self):
        self.repo.git("checkout", "-q", "main")
        self.repo.git("merge", "-q", "--ff-only", "feat")
        self.repo.git("checkout", "-q", "feat")
        steps = self.next_steps()
        self.assertNotIn("Run a review", steps)
        self.assertNotIn(DRAFT_STEP, steps)


class NotStartedCase(DraftStepCase):
    def setUp(self):
        super().setUp()
        self.write_purpose()


class WhenItsCommitIsPastMainAndNothingIsOwedTests(NotStartedCase):
    def test_has_no_purpose_lead(self):
        self.assertNotIn(PURPOSE_LEAD, self.full_status())


class WhenItHasNoCommitsPastMainAndNothingIsOwedTests(NotStartedCase):
    def setUp(self):
        super().setUp()
        self.repo.git("reset", "-q", "--hard", "main")

    def test_leads_with_its_purpose(self):
        self.assertIn(PURPOSE_LEAD, self.full_status())

    def test_says_nothing_of_a_review(self):
        self.assertNotIn("Review:", self.full_status())

    def test_offers_no_review_or_draft(self):
        steps = self.next_steps()
        self.assertNotIn(REVIEW_STEP, steps)
        self.assertNotIn(DRAFT_STEP, steps)

    def test_its_only_step_is_to_start_the_purpose(self):
        self.assertIn("\n1. Start the work the Purpose describes; ask for it, and it goes through building.", self.next_steps())


class WhenItsCommitsAreOnMainAndAChoreIsOfferedTests(NotStartedCase):
    def setUp(self):
        super().setUp()
        self.repo.git("reset", "-q", "--hard", "main")
        self.repo.git("branch", "-q", "spike/gone")
        add_idea(self.repo.path, "Will be orphaned", "--scope", "spike/gone")
        self.repo.git("branch", "-q", "-D", "spike/gone")

    def test_the_purpose_step_is_numbered_first(self):
        self.assertIn("\n1. Start the work the Purpose describes", self.next_steps())

    def test_the_chore_follows_it_as_optional(self):
        self.assertIn("\n2. Optional: Rescope the orphaned item to new work", self.next_steps())


class WithAnActiveBriefCase(NotStartedCase):
    def setUp(self):
        super().setUp()
        write_feature_md(self.repo.path)
        write_record(self.repo.path, 5, "brief", "Spec five")


class WhenItsCommitIsPastMainAndOnlyTheBriefIsOpenTests(WithAnActiveBriefCase):
    def test_is_offered_a_review(self):
        self.assertIn(REVIEW_STEP, self.next_steps())

    def test_is_not_told_to_start_building(self):
        self.assertNotIn(START_BUILDING_STEP, self.next_steps())


class WhenAFollowUpIsAlsoOwedHereTests(WithAnActiveBriefCase):
    def setUp(self):
        super().setUp()
        add_followup(self.repo.path, "Send exportId back")

    def test_leads_with_its_purpose(self):
        self.assertIn(PURPOSE_LEAD, self.full_status())


class WithAFollowUpOwedHereCase(NotStartedCase):
    def setUp(self):
        super().setUp()
        add_followup(self.repo.path, "Send exportId back")


class WhenNothingIsBuiltPassedOrReviewedTests(WithAFollowUpOwedHereCase):
    def test_leads_with_its_purpose(self):
        self.assertIn(PURPOSE_LEAD, self.full_status())

    def test_says_nothing_of_a_review(self):
        self.assertNotIn("**Review:**", self.full_status())

    def test_offers_no_review(self):
        self.assertNotIn(REVIEW_STEP, self.next_steps())

    def test_the_review_view_says_nothing_of_a_review(self):
        self.assertNotIn("**Review:**", self.full_status("--focus", "review"))

    def test_works_the_follow_up_first(self):
        self.assertTrue(self.next_steps().startswith("\n1. Work the open follow-up (1)"))

    def test_the_review_view_offers_no_review(self):
        self.assertNotIn(REVIEW_STEP, self.full_status("--focus", "review"))

    def test_the_review_view_works_the_follow_up(self):
        self.assertIn("1. Work the open follow-up (1)", self.next_steps("--focus", "review"))


class WhenAPassHasStartedTests(WithAFollowUpOwedHereCase):
    def setUp(self):
        super().setUp()
        run_ok("passes", "start", self.repo.path, "edge-cases", "--lenses", "edge-cases")

    def test_is_offered_a_review(self):
        self.assertIn(REVIEW_STEP, self.next_steps())


class WhenThePassLogCannotBeReadTests(WithAFollowUpOwedHereCase):
    def setUp(self):
        super().setUp()
        os.makedirs(paths.ledger(self.repo.path), exist_ok=True)
        with open(paths.passes(self.repo.path), "w") as f:
            f.write("- not a pass\n")

    def test_has_no_purpose_lead(self):
        self.assertNotIn(PURPOSE_LEAD, self.full_status())

    def test_is_offered_a_review(self):
        self.assertIn(REVIEW_STEP, self.next_steps())


class WhenAReviewRunExistsTests(WithAFollowUpOwedHereCase):
    def setUp(self):
        super().setUp()
        self.write_run()

    def test_has_no_purpose_lead(self):
        self.assertNotIn(PURPOSE_LEAD, self.full_status())


if __name__ == "__main__":
    unittest.main()
