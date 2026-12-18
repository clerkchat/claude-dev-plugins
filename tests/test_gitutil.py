import os
import unittest

from helpers import TempCase, count_git_runs, git, init_repo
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


class BranchRefTests(TempCase):
    def setUp(self):
        super().setUp()
        self.repo = init_repo(self.path("wt"), with_origin=False)

    def test_is_the_local_branch_when_it_exists(self):
        self.repo.git("branch", "feat")
        self.repo.git("update-ref", "refs/remotes/origin/feat", "HEAD")
        self.assertEqual(gitutil.branch_ref(self.repo.path, "feat"), "feat")

    def test_is_the_origin_ref_when_only_origin_has_the_branch(self):
        self.repo.git("update-ref", "refs/remotes/origin/feat", "HEAD")
        self.assertEqual(gitutil.branch_ref(self.repo.path, "feat"), "origin/feat")

    def test_is_empty_when_neither_has_the_branch(self):
        self.assertEqual(gitutil.branch_ref(self.repo.path, "feat"), "")


class WhenTheBranchHasNoCommitsYetTests(TempCase):
    def setUp(self):
        super().setUp()
        self.unborn = self.path("unborn")
        os.makedirs(self.unborn)
        git(self.unborn, "init", "-q", "-b", "main")

    def test_names_the_branch(self):
        self.assertEqual(gitutil.branch_of(self.unborn), "main")


class GitRunMemoryCase(TempCase):
    def setUp(self):
        super().setUp()
        self.repo = init_repo(self.path("wt"), with_origin=False)
        self.spawn_git = count_git_runs(self)

    def git_calls(self):
        return self.spawn_git.call_count


class ARepeatedReadOnlyQueryTests(GitRunMemoryCase):
    def test_runs_git_once(self):
        gitutil.common_dir(self.repo.path)
        gitutil.common_dir(self.repo.path)
        self.assertEqual(self.git_calls(), 1)


class ARepeatedRefListingTests(GitRunMemoryCase):
    def test_runs_git_once(self):
        gitutil.git(self.repo.path, "for-each-ref", "refs/heads/")
        gitutil.git(self.repo.path, "for-each-ref", "refs/heads/")
        self.assertEqual(self.git_calls(), 1)


class WhenAWorkingTreeReadComesBetweenTwoQueriesTests(GitRunMemoryCase):
    def test_the_second_query_is_still_remembered(self):
        gitutil.common_dir(self.repo.path)
        gitutil.git_run(self.repo.path, "check-ignore", "-q", ".clerk-dev")
        gitutil.common_dir(self.repo.path)
        self.assertEqual(self.git_calls(), 2)


class ARepeatedWorkingTreeReadTests(GitRunMemoryCase):
    def test_sees_a_file_changed_in_between(self):
        gitutil.git(self.repo.path, "diff", "--name-only")
        with open(os.path.join(self.repo.path, "file.txt"), "a") as f:
            f.write("changed\n")
        self.assertEqual(gitutil.git(self.repo.path, "diff", "--name-only"), "file.txt")


class AQueryThroughASymlinkToTheWorktreeTests(GitRunMemoryCase):
    def test_shares_the_answer_of_its_real_path(self):
        link = self.path("link")
        os.symlink(self.repo.path, link)
        gitutil.common_dir(self.repo.path)
        gitutil.common_dir(link)
        self.assertEqual(self.git_calls(), 1)


class WhenSymbolicRefWritesTests(GitRunMemoryCase):
    def test_a_new_target_is_seen_by_the_next_read(self):
        gitutil.branch_of(self.repo.path)
        gitutil.git(self.repo.path, "symbolic-ref", "HEAD", "refs/heads/elsewhere")
        self.assertEqual(gitutil.branch_of(self.repo.path), "elsewhere")

    def test_a_deleted_ref_is_seen_by_the_next_read(self):
        self.repo.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/heads/main")
        gitutil.git(self.repo.path, "symbolic-ref", "-q", "refs/remotes/origin/HEAD")
        gitutil.git(self.repo.path, "symbolic-ref", "-d", "refs/remotes/origin/HEAD")
        self.assertEqual(gitutil.git(self.repo.path, "symbolic-ref", "-q", "refs/remotes/origin/HEAD"), "")


class WhenAWriteComesBetweenTwoQueriesTests(GitRunMemoryCase):
    def test_the_second_query_runs_git(self):
        gitutil.branch_of(self.repo.path)
        gitutil.git(self.repo.path, "checkout", "-q", "-b", "other")
        self.assertEqual(gitutil.branch_of(self.repo.path), "other")


class AFailedQueryTests(GitRunMemoryCase):
    def ask_for_the_missing_origin_head(self):
        return gitutil.origin_head(self.repo.path)

    def test_runs_git_once_across_two_calls(self):
        self.ask_for_the_missing_origin_head()
        self.ask_for_the_missing_origin_head()
        self.assertEqual(self.git_calls(), 1)

    def test_runs_git_again_after_forget(self):
        self.ask_for_the_missing_origin_head()
        gitutil.forget()
        self.ask_for_the_missing_origin_head()
        self.assertEqual(self.git_calls(), 2)

    def test_a_failed_symbolic_ref_on_a_detached_head_runs_git_once(self):
        self.repo.git("checkout", "-q", "--detach")
        gitutil.branch_of(self.repo.path)
        gitutil.branch_of(self.repo.path)
        self.assertEqual(self.git_calls(), 1)

    def test_a_write_through_gitutil_clears_it(self):
        self.ask_for_the_missing_origin_head()
        gitutil.git(self.repo.path, "update-ref", "refs/remotes/origin/main", "HEAD")
        gitutil.git(self.repo.path, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        self.assertEqual(self.ask_for_the_missing_origin_head(), "main")


class AnErroringQueryTests(GitRunMemoryCase):
    def ask_for_a_ref_that_is_not_a_revision(self):
        return gitutil.git_run(self.repo.path, "rev-parse", "--abbrev-ref", "origin/HEAD")

    def test_exits_above_one_and_runs_git_again(self):
        self.assertEqual(self.ask_for_a_ref_that_is_not_a_revision().returncode, 128)
        self.ask_for_a_ref_that_is_not_a_revision()
        self.assertEqual(self.git_calls(), 2)

    def test_a_missing_ref_is_a_no_that_runs_git_once(self):
        gitutil.git(self.repo.path, "rev-parse", "--verify", "-q", "refs/heads/nope")
        gitutil.git(self.repo.path, "rev-parse", "--verify", "-q", "refs/heads/nope")
        self.assertEqual(self.git_calls(), 1)

    def test_a_ref_created_after_a_transient_failure_is_seen(self):
        self.ask_for_a_ref_that_is_not_a_revision()
        self.repo.git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.repo.git("symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/main")
        self.assertEqual(gitutil.git(self.repo.path, "rev-parse", "--abbrev-ref", "origin/HEAD"), "origin/main")


class AQueryWithInputTests(GitRunMemoryCase):
    def test_runs_git_each_time(self):
        gitutil.git_run(self.repo.path, "rev-parse", "HEAD", input="")
        gitutil.git_run(self.repo.path, "rev-parse", "HEAD", input="")
        self.assertEqual(self.git_calls(), 2)


if __name__ == "__main__":
    unittest.main()
