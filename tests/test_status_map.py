import unittest

from helpers import TempCase, add_followup, add_idea, ref_id, short_id, write_feature_md, write_file, write_record
import paths


def plan_body(brief):
    return f"1. Step one, brief {brief}. Done: when it runs.\n2. Step two, brief {brief}. Done: when it reads.\n3. Step three. Done: when it shows.\n"


BRIEF_BODY = "## Requirements\n\n1. One.\n2. Two.\n"
PIECES_BODY = "1. **Export job**: create the export.\n2. **Status endpoint**: read it back.\n"


class MapCase(TempCase):
    def setUp(self):
        super().setUp()
        self.repo = self.registered_repo("work", "api")
        self.repo.git("checkout", "-q", "-b", "feat")
        write_feature_md(self.repo.path)
        self.brief = write_record(self.repo.path, 5, "brief", "The brief", body=BRIEF_BODY)

    def plan(self, body=None):
        self.plan_record = write_record(self.repo.path, 4, "plan", "The plan", body=body or plan_body(self.brief))

    def milestone(self, *where, passes="prep"):
        mid = self.repo.build_ok("milestone", *where, "--passes", passes).split()[0]
        self.repo.build_ok("skip", mid, "prep", "--why", "nothing to reshape")
        return mid

    def subsumed(self, mid):
        self.repo.build_ok("subsumption", mid, "--kept", "0", "--removed", "0", "--simplified", "0")

    def map(self):
        return self.repo.status_ok("--map").splitlines()[1:]

    def everything(self):
        return self.repo.status_ok()


class WhenThePlanHasStepsTests(MapCase):
    def setUp(self):
        super().setUp()
        self.plan()
        self.subsumed(self.milestone("--step", ref_id(self.plan_record, 1)))
        self.milestone("--step", ref_id(self.plan_record, 2), passes="prep,happy-path")

    def test_the_header_names_the_feature_repository_and_branch(self):
        self.assertEqual(self.map()[0], "test · api (feat)")

    def test_lists_the_steps_in_order_marked_done_current_and_not_started(self):
        self.assertEqual(self.map()[1:], ["  [x] Step one", "  [>] Step two  <- the draft", "  [ ] Step three"])

    def test_an_open_handoff_on_the_current_steps_brief_says_what_is_happening(self):
        self.repo.build_ok("add", "Wire the reader", "--brief", self.brief, "--reqs", "1")
        self.assertIn("  [>] Step two  <- the draft: Wire the reader", self.map())

    def test_a_step_whose_passes_are_through_waits_on_its_subsumption_review(self):
        self.milestone("--step", ref_id(self.plan_record, 3), "--brief", self.brief)
        self.assertIn("  [>] Step three  <- the subsumption review", self.map())

    def test_a_step_built_by_a_record_entry_is_done(self):
        self.repo.build_ok("built", ref_id(self.plan_record, 3), "--commit", self.repo.commit("feat: step three"))
        self.assertIn("  [x] Step three", self.map())

    def test_the_default_status_shows_the_same_map_right_after_its_heading(self):
        lines = self.map()
        self.assertEqual(self.everything().splitlines()[3 : 5 + len(lines)], ["```", *lines, "```"])


class WhenAStepCitesItsBriefByItsShortFormTests(MapCase):
    def setUp(self):
        super().setUp()
        self.plan(plan_body(short_id(self.repo.path, self.brief)))

    def test_the_steps_words_leave_the_brief_out(self):
        self.assertEqual(self.map()[1:], ["  [ ] Step one", "  [ ] Step two", "  [ ] Step three"])


class WhenTheFeatureHasAnotherWorktreeTests(MapCase):
    def setUp(self):
        super().setUp()
        self.web = self.registered_repo("web", with_origin=False)
        self.web.git("checkout", "-q", "-b", "feat-web")
        table = "| Repo | Worktree |\n| --- | --- |\n" + f"| api | {self.repo.path} |\n| web | {self.web.path} |\n"
        write_file(paths.workspace(self.repo.path), table)

    def test_the_other_worktree_is_one_line_with_its_branch_and_step_progress(self):
        self.plan(plan_body(self.brief) + "4. web: Step four on the web. Done: when it renders.\n")
        self.assertEqual(self.map()[-1], "  web (feat-web): 0 of 1 step done")

    def test_steps_for_the_other_repository_are_left_out_here(self):
        self.plan(plan_body(self.brief) + "4. web: Step four on the web. Done: when it renders.\n")
        self.assertNotIn("Step four", "\n".join(self.map()[:-1]))

    def test_without_steps_of_its_own_the_other_worktree_shows_what_is_built(self):
        self.plan()
        self.assertEqual(self.map()[-1], "  web (feat-web): nothing built yet")

    def test_with_no_plan_the_map_still_shows_the_other_worktree(self):
        self.assertEqual(self.map(), ["test · api (feat)", "  web (feat-web): nothing built yet"])


class WhenAnotherWorktreeOfThisRepositorySharesTheHubTests(MapCase):
    def setUp(self):
        super().setUp()
        other = self.path("other")
        self.repo.git("worktree", "add", "-q", "-b", "feat-other", other)
        write_file(paths.workspace(other), f"Hub: {self.repo.path}\n")

    def test_it_is_named_by_the_config_row_of_this_repository(self):
        self.assertEqual(self.map(), ["test · api (feat)", "  api (feat-other): nothing built yet"])


class CountsLineTests(MapCase):
    def setUp(self):
        super().setUp()
        self.plan()

    def test_counts_the_follow_ups_owed_here_and_the_parked_ideas(self):
        add_followup(self.repo.path, "Send the export id")
        add_idea(self.repo.path, "Phone digits")
        add_idea(self.repo.path, "Retry on hangup")
        self.assertEqual(self.map()[-1], "  owed here: 1 follow-up · parked: 2 ideas")

    def test_leaves_out_a_part_that_is_zero(self):
        add_idea(self.repo.path, "Phone digits")
        self.assertEqual(self.map()[-1], "  parked: 1 idea")

    def test_is_left_out_when_both_are_zero(self):
        self.assertEqual(self.map()[-1], "  [ ] Step three")


class WhenThereIsNoPlanTests(MapCase):
    def setUp(self):
        super().setUp()
        write_record(self.repo.path, 6, "pieces", "The pieces", body=PIECES_BODY)
        self.subsumed(self.milestone("--brief", self.brief, "--piece", "Export job"))

    def test_lists_the_pieces_marked_by_their_milestones(self):
        self.assertEqual(self.map()[1:], ["  [x] Export job", "  [ ] Status endpoint"])


class WhenThereIsNothingToMapTests(MapCase):
    def test_the_map_prints_nothing(self):
        self.assertEqual(self.map(), [])

    def test_the_default_status_shows_no_map(self):
        self.assertNotIn("```", self.everything())


if __name__ == "__main__":
    unittest.main()
