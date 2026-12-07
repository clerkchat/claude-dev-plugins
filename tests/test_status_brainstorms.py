import unittest

from helpers import TempCase, short_id, write_feature_md, write_record

LEANING = "## Leaning\n\nTyped fragments beside the builder.\n"


class BrainstormStatusCase(TempCase):
    def setUp(self):
        super().setUp()
        self.repo = self.registered_repo("work")
        self.repo.git("checkout", "-q", "-b", "feat")
        write_feature_md(self.repo.path)
        self.brainstorm = write_record(self.repo.path, 1, "brainstorm", "Typed fragments", status="", body=LEANING)

    def status(self):
        code, out = self.repo.status()
        self.assertEqual(code, 0, out)
        return out


class BrainstormStatusTests(BrainstormStatusCase):
    def test_an_open_brainstorm_is_shown_with_its_leaning_and_picking_it_up_comes_first(self):
        out = self.status()
        brainstorm = short_id(self.repo.path, self.brainstorm)
        self.assertIn("1 open brainstorm", out)
        self.assertIn(f"brainstorm {brainstorm} Typed fragments, nothing settled from it yet: Typed fragments beside the builder.", out)
        self.assertIn(f"1. Pick up the brainstorm {brainstorm} Typed fragments", out)

    def test_a_brainstorm_a_record_settles_from_is_not_open(self):
        write_record(self.repo.path, 2, "decision", "Fragments", extra=f"from: {self.brainstorm}\n")
        out = self.status()
        self.assertNotIn("open brainstorm", out)
        self.assertNotIn("Pick up the brainstorm", out)


class WhenAnActiveRecordDoesNotSettleFromItTests(BrainstormStatusCase):
    def setUp(self):
        super().setUp()
        write_record(self.repo.path, 2, "decision", "Unrelated")

    def test_picking_it_up_still_comes_first_while_nothing_is_built(self):
        self.assertIn(f"1. Pick up the brainstorm {short_id(self.repo.path, self.brainstorm)} Typed fragments", self.status())


class WhenTheBranchHasACommitPastMainTests(BrainstormStatusCase):
    def setUp(self):
        super().setUp()
        self.repo.commit("feat: the change")

    def test_is_offered_a_review(self):
        self.assertIn("Run a review", self.status())


if __name__ == "__main__":
    unittest.main()
