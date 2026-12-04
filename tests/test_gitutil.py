import os
import unittest

from helpers import TempCase, git, init_repo
import gitutil


class BranchOfTests(TempCase):
    def setUp(self):
        super().setUp()
        self.repo = init_repo(self.path("wt"), with_origin=False)

    def test_names_the_checked_out_branch(self):
        self.assertEqual(gitutil.branch_of(self.repo.path), "main")

    def test_is_empty_on_a_detached_head(self):
        self.repo.git("checkout", "-q", "--detach")
        self.assertEqual(gitutil.branch_of(self.repo.path), "")


class WhenTheBranchHasNoCommitsYetTests(TempCase):
    def setUp(self):
        super().setUp()
        self.unborn = self.path("unborn")
        os.makedirs(self.unborn)
        git(self.unborn, "init", "-q", "-b", "main")

    def test_names_the_branch(self):
        self.assertEqual(gitutil.branch_of(self.unborn), "main")


if __name__ == "__main__":
    unittest.main()
