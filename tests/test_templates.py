import collections
import os
import unittest
from unittest import mock

import helpers
from helpers import Repo, TempCase, TemplateStore, content, git, naming, paths_under, relocated, write_file, write_record
import config
import paths

BUILT_IN = collections.defaultdict(list)


def started(host, case_class):
    test = case_class()
    host.addCleanup(test.doCleanups)
    test.setUp()
    return test


def tree(test):
    return {os.path.relpath(path, test.tmp): content(path).replace(os.fsencode(test.tmp), b"<tmp>") for path in paths_under(test.tmp)}


class TemplateCase(TempCase):
    def setUp(self):
        super().setUp()
        self.start_from_template()

    def build_template(self):
        BUILT_IN[type(self).build_template].append(self.tmp)


class NoteCase(TemplateCase):
    NOTE = "notes/note.md"

    def build_template(self):
        super().build_template()
        self.note = self.path(self.NOTE)
        write_file(self.note, f"written in {self.tmp}\n")


class InheritingCase(NoteCase):
    pass


class OverridingCase(NoteCase):
    ADDED = "notes/added.md"

    def build_template(self):
        super().build_template()
        write_file(self.path(self.ADDED), "added\n")


def case_never_built():
    class FreshCase(NoteCase):
        def build_template(self):
            super().build_template()

    return FreshCase


class SharedTemplateTests(NoteCase):
    def test_a_test_starts_with_the_tree_and_the_attributes_the_builder_made(self):
        self.assertEqual(content(self.note), f"written in {self.tmp}\n".encode())

    def test_a_later_test_does_not_build_again(self):
        started(self, NoteCase)
        self.assertEqual(len(BUILT_IN[NoteCase.build_template]), 1)

    def test_a_class_that_inherits_the_builder_shares_its_template(self):
        started(self, InheritingCase)
        self.assertEqual(len(BUILT_IN[NoteCase.build_template]), 1)


class OverriddenBuilderTests(NoteCase):
    def setUp(self):
        super().setUp()
        self.overriding = started(self, OverridingCase)

    def test_its_tests_start_with_what_the_override_added(self):
        self.assertTrue(os.path.exists(self.overriding.path(OverridingCase.ADDED)))

    def test_tests_of_the_inherited_builder_start_without_it(self):
        self.assertFalse(os.path.exists(self.path(OverridingCase.ADDED)))

    def test_its_template_is_built_once_from_scratch(self):
        started(self, OverridingCase)
        self.assertEqual(len(BUILT_IN[OverridingCase.build_template]), 1)


class TheTestThatBuildsTests(unittest.TestCase):
    def setUp(self):
        case = case_never_built()
        self.building = started(self, case)
        self.later = started(self, case)

    def test_it_starts_from_the_tree_a_later_test_gets(self):
        self.assertEqual(tree(self.building), tree(self.later))

    def test_it_holds_the_attributes_a_later_test_gets(self):
        self.assertEqual(
            (os.path.relpath(self.building.note, self.building.tmp), os.path.relpath(self.later.note, self.later.tmp)),
            (NoteCase.NOTE, NoteCase.NOTE),
        )


class EndOfModuleTests(unittest.TestCase):
    def setUp(self):
        self.store = TemplateStore()
        self.module_cleanups = []
        for patcher in (
            mock.patch.object(helpers, "TEMPLATES", self.store),
            mock.patch.object(unittest, "addModuleCleanup", self.module_cleanups.append),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.addCleanup(self.end_module)
        self.case = case_never_built()
        started(self, self.case)
        self.stored = self.store.directory.name

    def end_module(self):
        while self.module_cleanups:
            self.module_cleanups.pop()()

    def test_the_templates_are_kept_until_the_module_ends(self):
        self.assertEqual(os.listdir(self.stored), ["0"])

    def test_the_end_of_the_module_removes_the_stored_trees(self):
        self.end_module()
        self.assertFalse(os.path.exists(self.stored))

    def test_a_test_of_the_next_module_builds_again(self):
        self.end_module()
        started(self, self.case)
        self.assertEqual(len(BUILT_IN[self.case.build_template]), 2)


class RefusalTests:
    OFFENDER = None

    def refusal(self):
        with self.assertRaises(AssertionError) as refused:
            self.start_from_template()
        return str(refused.exception)

    def test_storing_fails_with_a_message_naming_the_offender(self):
        self.assertIn(self.OFFENDER, self.refusal())

    def test_no_template_is_stored(self):
        self.refusal()
        self.assertNotIn(type(self).build_template, helpers.TEMPLATES.templates)


class WhenASymlinkNamesTheBuildDirectoryTests(RefusalTests, TempCase):
    OFFENDER = "shortcut"

    def build_template(self):
        os.symlink(self.path("target"), self.path(self.OFFENDER))


class WhenAFileThatIsNotTextNamesTheBuildDirectoryTests(RefusalTests, TempCase):
    OFFENDER = "packed.bin"

    def build_template(self):
        with open(self.path(self.OFFENDER), "wb") as f:
            f.write(b"\0" + os.fsencode(self.tmp))


class WhenAnAttributeCannotBeRelocatedTests(RefusalTests, TempCase):
    OFFENDER = "self.stub"

    def build_template(self):
        self.stub = mock.Mock()


class WhenASymlinkNamesAPathInsideTheTreeTests(TemplateCase):
    def build_template(self):
        super().build_template()
        write_file(self.path("target.md"), "text\n")
        os.symlink("target.md", self.path("shortcut"))

    def test_it_is_copied_as_a_symlink(self):
        self.assertEqual(os.readlink(self.path("shortcut")), "target.md")


class RelocatedTests(unittest.TestCase):
    def relocated(self, value):
        return relocated(value, "/built", "/copy")

    def test_a_path_under_the_build_directory_names_the_tests_directory(self):
        self.assertEqual(self.relocated("/built/api"), "/copy/api")

    def test_a_number_a_boolean_and_none_pass_through(self):
        self.assertEqual(self.relocated([3, 0.5, True, None]), [3, 0.5, True, None])

    def test_a_dictionary_is_relocated_in_its_keys_and_values(self):
        self.assertEqual(self.relocated({"/built/api": {"HOME": "/built/home"}}), {"/copy/api": {"HOME": "/copy/home"}})

    def test_a_list_is_relocated_into_a_new_list(self):
        built = ["/built/api"]
        moved = self.relocated(built)
        self.assertEqual((moved, built), (["/copy/api"], ["/built/api"]))

    def test_a_tuple_stays_a_tuple(self):
        self.assertEqual(self.relocated(("/built/api", 1)), ("/copy/api", 1))

    def test_a_namedtuple_keeps_its_type(self):
        moved = self.relocated(config.Repo("api", "/built/api", "main"))
        self.assertEqual((type(moved), moved.checkout), (config.Repo, "/copy/api"))

    def test_anything_else_is_refused(self):
        with self.assertRaises(TypeError):
            self.relocated([{"/built/api"}])


class RelocatedRepoTests(unittest.TestCase):
    def setUp(self):
        self.built = Repo("/built/api")
        self.built.origin, self.built.base, self.built.counter = "/built/api.remote/origin.git", "0a1b2c3", 4
        self.moved = relocated(self.built, "/built", "/copy")

    def test_its_paths_name_the_tests_directory(self):
        self.assertEqual((self.moved.path, self.moved.origin), ("/copy/api", "/copy/api.remote/origin.git"))

    def test_it_keeps_the_base_and_the_count_the_builder_left(self):
        self.assertEqual((self.moved.base, self.moved.counter), ("0a1b2c3", 4))

    def test_the_builders_repo_is_left_as_built(self):
        self.assertEqual(self.built.path, "/built/api")


class TreeCase(TemplateCase):
    MAIN, ORIGIN, WORKTREE, BRANCH = "api/api-main", "api/api-main.remote/origin.git", "api/feat", "feat/x"

    def build_template(self):
        super().build_template()
        self.repo = self.registered_repo(self.MAIN, "api")
        self.built = self.repo.commit("feat: built")
        self.worktree = self.path(self.WORKTREE)
        self.repo.git("worktree", "add", "-q", "-b", self.BRANCH, self.worktree)
        self.env = {"HOME": self.path("home")}


class LaterTestCase(unittest.TestCase):
    """Its test starts after another test of the module ended, so the build directory is not its own and is gone."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        earlier = TreeCase()
        cls.addClassCleanup(earlier.doCleanups)
        earlier.setUp()
        earlier.doCleanups()

    def setUp(self):
        self.build_directory = BUILT_IN[TreeCase.build_template][0]
        self.test = started(self, TreeCase)
        self.main, self.origin, self.worktree = map(self.test.path, (TreeCase.MAIN, TreeCase.ORIGIN, TreeCase.WORKTREE))


class CopyTests(LaterTestCase):
    def test_origin_names_the_copys_bare_repository(self):
        self.assertEqual(git(self.main, "remote", "get-url", "origin"), self.origin)

    def test_the_linked_worktree_names_the_copys_main_checkout(self):
        self.assertEqual(git(self.worktree, "rev-parse", "--git-common-dir"), os.path.join(self.main, ".git"))

    def test_worktree_list_lists_only_the_copys_paths(self):
        listed = git(self.main, "worktree", "list", "--porcelain").splitlines()
        self.assertEqual([line for line in listed if line.startswith("worktree ")], [f"worktree {self.main}", f"worktree {self.worktree}"])

    def test_the_config_file_lists_the_copys_repositories(self):
        self.assertEqual(config.read_raw(self.test.config_file).repos, [config.Repo("api", self.main, "main")])

    def test_no_file_or_symlink_names_the_build_directory(self):
        self.assertEqual(naming(self.test.tmp, self.build_directory), [])

    def test_the_build_directory_is_gone(self):
        self.assertFalse(os.path.exists(self.build_directory))

    def test_fsck_passes_in_the_main_checkout(self):
        self.assertEqual(git(self.main, "fsck", "--no-dangling"), "")

    def test_fsck_passes_in_the_origin(self):
        self.assertEqual(git(self.origin, "fsck", "--no-dangling"), "")

    def test_a_commit_in_the_linked_worktree_is_pushed_to_the_copys_origin(self):
        Repo(self.worktree).commit("feat: pushed")
        git(self.worktree, "push", "-q", "origin", TreeCase.BRANCH)
        self.assertEqual(git(self.origin, "log", "-1", "--format=%s", TreeCase.BRANCH), "feat: pushed")


class AttributeTests(LaterTestCase):
    def test_a_repo_names_the_copy(self):
        self.assertEqual((self.test.repo.path, self.test.repo.origin), (self.main, self.origin))

    def test_a_path_names_the_copy(self):
        self.assertEqual(self.test.worktree, self.worktree)

    def test_an_environment_names_the_copy(self):
        self.assertEqual(self.test.env, {"HOME": self.test.path("home")})

    def test_configured_names_the_copy(self):
        self.assertEqual(self.test.configured.repos, [config.Repo("api", self.main, "main")])

    def test_a_hash_the_builder_kept_names_a_commit_in_the_copy(self):
        self.assertEqual(self.test.repo.find("feat: built"), self.test.built)


class ChangeTests(LaterTestCase):
    def later(self):
        return started(self, TreeCase)

    def test_a_commit_is_in_no_later_tests_copy(self):
        self.test.repo.commit("feat: changed")
        self.assertEqual(self.later().repo.find("feat: changed"), "")

    def test_a_commit_leaves_a_later_tests_repo_at_the_count_the_builder_left(self):
        self.test.repo.commit("feat: changed")
        self.assertEqual(self.later().repo.counter, 2)

    def test_a_push_to_origin_is_in_no_later_tests_copy(self):
        self.test.repo.git("push", "-q", "origin", "main:pushed")
        self.assertEqual(git(self.later().repo.origin, "branch", "--list", "pushed"), "")

    def test_a_removed_worktree_is_still_in_a_later_tests_copy(self):
        self.test.repo.git("worktree", "remove", self.worktree)
        self.assertTrue(os.path.isdir(self.later().worktree))

    def test_a_written_record_is_in_no_later_tests_copy(self):
        write_record(self.worktree, 1, "decision", "Decision one")
        self.assertFalse(os.path.exists(paths.records_dir(self.later().worktree)))
