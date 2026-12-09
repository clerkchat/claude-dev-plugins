import contextlib
import glob
import io
import os
import unittest
from unittest import mock

from helpers import ROOT, TempCase, exit_message, init_repo, write_file
import loading

affected_tests = loading.load_path(os.path.join(ROOT, "scripts", "affected-tests.py"))

SCRIPTS = "plugins/clerk-dev/scripts/"
FIXTURE = {
    SCRIPTS + "leaf.py": "LEAF = 1\n",
    SCRIPTS + "middle.py": "import leaf\n",
    SCRIPTS + "top-level.py": "import middle\n",
    SCRIPTS + "shared.py": "SHARED = 1\n",
    SCRIPTS + "reader.py": 'PASSES = "passes.md"\n',
    SCRIPTS + "agent_reader.py": 'AGENTS = os.path.join(PLUGIN, "agents")\n',
    "tests/helpers.py": (
        "import shared\n"
        'ROOT = "/"\n'
        "def read_shared():\n    return shared.SHARED\n"
        "def wrapper():\n    return read_shared()\n"
        "class Base:\n    shared_value = read_shared()\n"
        "class Derived(Base):\n    pass\n"
        "def takes_shared(shared):\n    return shared\n"
        "def assigns_shared():\n    shared = 1\n    return shared\n"
    ),
    "tests/test_leaf.py": "import leaf\n",
    "tests/test_middle.py": "import middle\n",
    "tests/test_top.py": 'top = load_script("top-level.py")\n',
    "tests/test_shared.py": "from helpers import ROOT\n",
    "tests/test_names_reader.py": "from helpers import read_shared\n",
    "tests/test_names_wrapper.py": "from helpers import wrapper\n",
    "tests/test_names_derived.py": "from helpers import Derived\n",
    "tests/test_uses_attribute.py": "import helpers\n\nhelpers.read_shared()\n",
    "tests/test_names_parameter.py": "from helpers import takes_shared\n",
    "tests/test_names_local.py": "from helpers import assigns_shared\n",
    "tests/test_every_script.py": 'paths = glob.glob(os.path.join(SCRIPTS, "*.py"))\n',
    "tests/test_skill_text.py": "text = read(SKILLS)\n",
    "tests/test_reader.py": "import reader\n",
    "tests/test_agents.py": "import agent_reader\n",
    "tests/test_hooks.py": 'HOOKS = os.path.join(ROOT, ".githooks")\n',
    "tests/test_version.py": 'BUMP = os.path.join(ROOT, "scripts", "bump-version.py")\n',
}


class FixtureTreeCase(TempCase):
    def setUp(self):
        super().setUp()
        self.root = self.path("repo")
        for path, text in FIXTURE.items():
            write_file(os.path.join(self.root, path), text)

    def affected(self, *changed):
        return affected_tests.affected(list(changed), self.root)


class ChangedTestModuleTests(FixtureTreeCase):
    def test_a_changed_test_module_is_affected_itself(self):
        self.assertEqual(self.affected("tests/test_leaf.py"), ["test_leaf"])

    def test_a_deleted_test_module_is_not_affected(self):
        self.assertEqual(self.affected("tests/test_deleted_long_ago.py"), [])


class ChangedScriptTests(FixtureTreeCase):
    def test_a_script_affects_what_imports_runs_or_reads_it_directly_or_through_another_script(self):
        self.assertEqual(self.affected(SCRIPTS + "leaf.py"), ["test_every_script", "test_leaf", "test_middle", "test_top"])

    def test_a_script_leaves_out_modules_that_reach_only_what_it_imports(self):
        self.assertEqual(self.affected(SCRIPTS + "middle.py"), ["test_every_script", "test_middle", "test_top"])


class ChangedScriptThroughTestHelpersTests(FixtureTreeCase):
    def test_a_module_naming_only_definitions_that_do_not_reach_the_script_is_not_affected(self):
        self.assertNotIn("test_shared", self.affected(SCRIPTS + "shared.py"))

    def test_a_module_naming_a_definition_that_references_the_script_is_affected(self):
        self.assertIn("test_names_reader", self.affected(SCRIPTS + "shared.py"))

    def test_a_module_naming_a_definition_that_calls_another_definition_is_affected(self):
        self.assertIn("test_names_wrapper", self.affected(SCRIPTS + "shared.py"))

    def test_a_module_naming_a_definition_whose_base_class_reaches_the_script_is_affected(self):
        self.assertIn("test_names_derived", self.affected(SCRIPTS + "shared.py"))

    def test_a_module_using_a_definition_as_a_helpers_attribute_is_affected(self):
        self.assertIn("test_uses_attribute", self.affected(SCRIPTS + "shared.py"))

    def test_a_module_naming_a_definition_whose_parameter_shares_the_script_name_is_not_affected(self):
        self.assertNotIn("test_names_parameter", self.affected(SCRIPTS + "shared.py"))

    def test_a_module_naming_a_definition_whose_local_variable_shares_the_script_name_is_not_affected(self):
        self.assertNotIn("test_names_local", self.affected(SCRIPTS + "shared.py"))


class ChangedScriptWithRecordedMapTests(FixtureTreeCase):
    EXECUTED = {"test_top": {"top-level", "middle", "leaf"}, "test_middle": {"middle"}, "test_leaf": set()}

    def affected(self, *changed):
        return affected_tests.affected(list(changed), self.root, self.EXECUTED)

    def test_a_module_whose_entry_names_the_script_is_affected(self):
        self.assertIn("test_top", self.affected(SCRIPTS + "leaf.py"))

    def test_a_module_whose_own_text_names_the_script_is_affected(self):
        self.assertIn("test_leaf", self.affected(SCRIPTS + "leaf.py"))

    def test_a_module_reaching_the_script_only_through_imports_it_did_not_run_is_not_affected(self):
        self.assertNotIn("test_middle", self.affected(SCRIPTS + "leaf.py"))

    def test_a_module_without_an_entry_keeps_its_reach_through_the_test_helpers(self):
        self.assertIn("test_names_reader", self.affected(SCRIPTS + "shared.py"))


class RepositoryReachTests(unittest.TestCase):
    def test_a_script_change_affects_fewer_modules_than_the_whole_suite(self):
        total = len(glob.glob(os.path.join(ROOT, "tests", "test_*.py")))
        affected = affected_tests.affected(["plugins/clerk-dev/scripts/stale-findings.py"])
        self.assertLess(len(affected), total)


class DeletedScriptTests(FixtureTreeCase):
    def setUp(self):
        super().setUp()
        os.remove(os.path.join(self.root, SCRIPTS + "leaf.py"))

    def test_a_deleted_script_affects_what_reached_it(self):
        self.assertEqual(self.affected(SCRIPTS + "leaf.py"), ["test_every_script", "test_leaf", "test_middle", "test_top"])


class ChangedMarkdownTests(FixtureTreeCase):
    def test_a_skill_affects_only_the_modules_that_read_plugin_text(self):
        self.assertEqual(self.affected("plugins/clerk-dev/skills/pr-draft/SKILL.md"), ["test_skill_text"])

    def test_a_markdown_file_a_script_names_affects_that_script_modules(self):
        self.assertEqual(self.affected("plugins/clerk-dev/skills/pass/passes.md"), ["test_every_script", "test_reader", "test_skill_text"])

    def test_an_agent_file_affects_the_modules_of_the_script_that_reads_agents(self):
        self.assertEqual(self.affected("plugins/clerk-dev/agents/lens-credit.md"), ["test_agents", "test_every_script", "test_skill_text"])


class UnmappedChangeTests(FixtureTreeCase):
    def assert_full(self, *paths):
        self.assertEqual(self.affected(*paths), affected_tests.FULL)

    def test_the_test_helpers_mean_the_full_suite(self):
        self.assert_full("tests/helpers.py")

    def test_the_plugin_manifest_means_the_full_suite(self):
        self.assert_full("plugins/clerk-dev/.claude-plugin/plugin.json")

    def test_the_lint_config_means_the_full_suite(self):
        self.assert_full("ruff.toml")

    def test_a_new_kind_of_file_means_the_full_suite(self):
        self.assert_full("plugins/clerk-dev/skills/pr-draft/diagram.png")

    def test_one_unmapped_path_among_mapped_ones_means_the_full_suite(self):
        self.assert_full("tests/test_leaf.py", "ruff.toml")


class RepositoryFileTests(FixtureTreeCase):
    def test_the_contributor_notes_affect_no_test(self):
        self.assertEqual(self.affected("CLAUDE.md"), [])

    def test_a_bytecode_cache_affects_no_test(self):
        self.assertEqual(self.affected("tests/__pycache__/helpers.cpython-312.pyc"), [])

    def test_a_finder_file_affects_no_test(self):
        self.assertEqual(self.affected(".DS_Store"), [])

    def test_a_repository_script_affects_the_modules_that_name_it(self):
        self.assertEqual(self.affected("scripts/bump-version.py"), ["test_version"])

    def test_a_git_hook_affects_the_modules_that_name_the_hooks_directory(self):
        self.assertEqual(self.affected(".githooks/pre-commit"), ["test_hooks"])


class ChangedPathsTests(TempCase):
    def setUp(self):
        super().setUp()
        self.repo = init_repo(self.path("repo"), with_origin=False)
        self.repo.git("checkout", "-q", "-b", "feat")
        self.repo.commit("feat change", "committed.txt")

    def changed(self, rev=None):
        return affected_tests.changed_paths(rev, self.repo.path)

    def test_the_default_covers_commits_since_the_merge_base_with_main(self):
        self.assertEqual(self.changed(), ["committed.txt"])

    def test_a_revision_covers_only_changes_since_it(self):
        self.assertEqual(self.changed("HEAD"), [])

    def test_an_untracked_file_counts(self):
        write_file(os.path.join(self.repo.path, "untracked.txt"), "new\n")
        self.assertEqual(self.changed("HEAD"), ["untracked.txt"])

    def test_a_rename_lists_the_old_path(self):
        self.repo.git("mv", "committed.txt", "renamed.txt")
        self.assertEqual(self.changed("HEAD"), ["committed.txt", "renamed.txt"])

    def test_a_failing_git_command_exits_with_its_error(self):
        message = exit_message(affected_tests.changed_paths, "no-such-revision", self.repo.path)
        self.assertTrue(message.startswith("git diff --name-only --no-renames no-such-revision failed:"), message)


RECORDED_PRELUDE = (
    "import os\nimport sys\nimport unittest\n\n"
    'sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugins", "clerk-dev", "scripts"))\n'
    "import idle\nimport ran\n\n\n"
)
RECORDED_SUITE = {
    SCRIPTS + "ran.py": "def run():\n    return 1\n",
    SCRIPTS + "idle.py": "def idle():\n    return 2\n",
    "tests/test_runs.py": RECORDED_PRELUDE + "class Runs(unittest.TestCase):\n    def test_runs(self):\n        ran.run()\n",
    "tests/test_runs_too.py": RECORDED_PRELUDE + "class RunsToo(unittest.TestCase):\n    def test_runs(self):\n        ran.run()\n",
    "tests/test_imports.py": RECORDED_PRELUDE + "class Imports(unittest.TestCase):\n    def test_nothing(self):\n        pass\n",
    "tests/test_class_setup.py": (
        RECORDED_PRELUDE
        + "class ClassSetUp(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n        idle.idle()\n\n    def test_nothing(self):\n        pass\n"
    ),
    "tests/test_fails.py": RECORDED_PRELUDE + "class Fails(unittest.TestCase):\n    def test_fails(self):\n        self.fail()\n",
}


class RecordedRunCase(TempCase):
    def setUp(self):
        super().setUp()
        self.root = self.path("repo")
        for path, text in RECORDED_SUITE.items():
            write_file(os.path.join(self.root, path), text)
        self.executed_map = self.path("executed.json")

    def run_recorded(self, *modules):
        return affected_tests.run_tests(list(modules), self.root, self.executed_map, capture_output=True)

    def entry(self, module):
        return affected_tests.read_executed(self.executed_map)[module]


class RecordedRunTests(RecordedRunCase):
    def setUp(self):
        super().setUp()
        self.run_recorded("test_runs", "test_runs_too", "test_imports", "test_class_setup")

    def test_a_module_that_runs_a_script_in_process_is_recorded_with_it(self):
        self.assertEqual(self.entry("test_runs"), {"ran"})

    def test_a_module_that_only_imports_scripts_is_recorded_with_none(self):
        self.assertEqual(self.entry("test_imports"), set())

    def test_a_script_an_earlier_module_ran_is_recorded_again_for_a_later_one(self):
        self.assertEqual(self.entry("test_runs_too"), {"ran"})

    def test_a_script_a_class_setup_runs_is_recorded_for_its_module(self):
        self.assertEqual(self.entry("test_class_setup"), {"idle"})


class RerecordedRunTests(RecordedRunCase):
    def setUp(self):
        super().setUp()
        affected_tests.write_executed(self.executed_map, {"test_runs": {"idle"}, "test_imports": {"idle"}})
        self.run_recorded("test_runs")

    def test_the_entry_of_a_module_it_ran_is_replaced(self):
        self.assertEqual(self.entry("test_runs"), {"ran"})

    def test_the_entry_of_a_module_it_did_not_run_stays(self):
        self.assertEqual(self.entry("test_imports"), {"idle"})


class RecordedRunStatusTests(RecordedRunCase):
    def test_a_passing_run_exits_with_success(self):
        self.assertEqual(self.run_recorded("test_runs"), 0)

    def test_a_failing_run_exits_with_failure(self):
        self.assertEqual(self.run_recorded("test_fails"), 1)


class UnreadableMapTests(TempCase):
    def read_with_warning(self, text):
        path = self.path("executed.json")
        write_file(path, text)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            return affected_tests.read_executed(path), err.getvalue(), path

    def test_a_map_that_is_not_json_reads_as_empty_and_warns_with_its_file(self):
        executed, warning, path = self.read_with_warning("{not json")
        self.assertEqual(executed, {})
        self.assertIn(path, warning)

    def test_a_map_that_is_not_an_object_of_script_lists_reads_as_empty_and_warns(self):
        executed, warning, _ = self.read_with_warning('{"test_runs": "ran"}')
        self.assertEqual(executed, {})
        self.assertNotEqual(warning, "")

    def test_a_missing_map_reads_as_empty_silently(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(affected_tests.read_executed(self.path("missing.json")), {})
        self.assertEqual(err.getvalue(), "")

    def test_a_recorded_run_replaces_an_unreadable_map_without_warning(self):
        path = self.path("executed.json")
        write_file(path, "{not json")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            affected_tests.write_executed(path, {"test_runs": {"ran"}})
        self.assertEqual(err.getvalue(), "")
        self.assertEqual(affected_tests.read_executed(path), {"test_runs": {"ran"}})


class HeldToolIdTests(RecordedRunCase):
    def setUp(self):
        super().setUp()
        affected_tests.write_executed(self.executed_map, {"test_imports": {"idle"}})
        patcher = mock.patch.object(affected_tests.sys.monitoring, "use_tool_id", side_effect=ValueError)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.main = mock.patch.object(affected_tests.unittest, "main", return_value="ran").start()
        self.addCleanup(mock.patch.stopall)
        with contextlib.redirect_stderr(io.StringIO()) as self.err, contextlib.chdir(self.root):
            self.result = affected_tests.record_tests(self.executed_map, ["test_runs"])

    def test_the_tests_run_without_recording(self):
        self.assertEqual(self.result, "ran")

    def test_a_note_says_recording_was_skipped(self):
        self.assertIn("running without recording", self.err.getvalue())

    def test_the_map_stays_as_it_was(self):
        self.assertEqual(affected_tests.read_executed(self.executed_map), {"test_imports": {"idle"}})


class MainCase(unittest.TestCase):
    def setUp(self):
        self.changed_paths = self.patch("changed_paths", return_value=["a changed path"])
        self.executed_map_path = self.patch("executed_map_path", return_value="executed.json")
        self.read_executed = self.patch("read_executed", return_value={"test_ids": {"ids"}})
        self.affected = self.patch("affected", return_value=[])
        self.run_tests = self.patch("run_tests", return_value=0)

    def patch(self, name, **keywords):
        patcher = mock.patch.object(affected_tests, name, **keywords)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def run_main(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            affected_tests.main(list(argv))
        return out.getvalue()

    def run_main_exit_code(self, *argv):
        with self.assertRaises(SystemExit) as exited:
            self.run_main(*argv)
        return exited.exception.code


class MainTests(MainCase):
    def test_the_revision_given_narrows_the_changed_paths(self):
        self.run_main("HEAD")
        self.changed_paths.assert_called_once_with("HEAD")

    def test_no_revision_leaves_the_default_to_the_changed_paths(self):
        self.run_main()
        self.changed_paths.assert_called_once_with(None)

    def test_the_changed_paths_are_mapped_with_the_recorded_map(self):
        self.run_main()
        self.affected.assert_called_once_with(["a changed path"], executed={"test_ids": {"ids"}})

    def test_the_recorded_map_is_read_from_the_git_directory(self):
        self.run_main()
        self.read_executed.assert_called_once_with("executed.json")

    def test_all_prints_the_marker_whatever_changed(self):
        self.assertEqual(self.run_main("--all"), "FULL\n")

    def test_no_affected_module_prints_an_empty_line(self):
        self.assertEqual(self.run_main(), "\n")

    def test_modules_print_space_separated_on_one_line(self):
        self.affected.return_value = ["test_ids", "test_paths"]
        self.assertEqual(self.run_main(), "test_ids test_paths\n")

    def test_an_unmapped_change_prints_the_marker(self):
        self.affected.return_value = affected_tests.FULL
        self.assertEqual(self.run_main(), "FULL\n")

    def test_two_revisions_exit_with_the_usage(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(self.run_main_exit_code("HEAD", "main"), 2)
        self.assertIn("usage: affected-tests.py", err.getvalue())


class RunTests(MainCase):
    def test_run_with_no_affected_module_runs_nothing(self):
        self.assertEqual(self.run_main("--run"), "no affected tests\n")
        self.run_tests.assert_not_called()

    def test_run_runs_the_affected_modules(self):
        self.affected.return_value = ["test_ids", "test_paths"]
        self.run_main_exit_code("--run")
        self.run_tests.assert_called_once_with(["test_ids", "test_paths"])

    def test_run_runs_the_whole_suite_on_the_marker(self):
        self.affected.return_value = affected_tests.FULL
        self.run_main_exit_code("--run")
        self.run_tests.assert_called_once_with("FULL")

    def test_run_all_runs_the_whole_suite(self):
        self.run_main_exit_code("--run", "--all")
        self.run_tests.assert_called_once_with("FULL")

    def test_run_exits_with_a_passing_test_run_status(self):
        self.affected.return_value = ["test_ids"]
        self.assertEqual(self.run_main_exit_code("--run"), 0)

    def test_run_exits_with_a_failing_test_run_status(self):
        self.affected.return_value = ["test_ids"]
        self.run_tests.return_value = 1
        self.assertEqual(self.run_main_exit_code("--run"), 1)
