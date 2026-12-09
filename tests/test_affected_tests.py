import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from helpers import ROOT, TempCase, exit_message, init_repo, run_path_in_process, write_file
import loading

RECORD_TESTS = os.path.join(ROOT, "scripts", "record-tests.py")
affected_tests = loading.load_path(os.path.join(ROOT, "scripts", "affected-tests.py"))
record_tests = loading.load_path(RECORD_TESTS)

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


def patch(case, target, name, **keywords):
    patcher = mock.patch.object(target, name, **keywords)
    case.addCleanup(patcher.stop)
    return patcher.start()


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

    def test_a_script_the_test_helpers_import_affects_only_the_modules_whose_named_definitions_reach_it(self):
        self.assertEqual(
            self.affected(SCRIPTS + "shared.py"), ["test_every_script", "test_names_derived", "test_names_reader", "test_names_wrapper", "test_uses_attribute"]
        )


class ChangedScriptWithExecutedMapTests(FixtureTreeCase):
    EXECUTED = {
        "test_top": {"top-level", "middle", "leaf"},
        "test_middle": {"middle"},
        "test_leaf": set(),
        "test_subprocess": set(),
        "test_in_process": {"top-level"},
    }

    def setUp(self):
        super().setUp()
        write_file(os.path.join(self.root, "tests", "test_subprocess.py"), 'run_in_subprocess("top-level")\n')
        write_file(os.path.join(self.root, "tests", "test_in_process.py"), 'run_ok("top-level")\n')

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

    def test_a_module_that_runs_a_script_in_a_subprocess_is_affected_by_what_the_script_imports(self):
        self.assertIn("test_subprocess", self.affected(SCRIPTS + "leaf.py"))

    def test_a_module_that_runs_a_script_in_process_is_affected_only_by_what_its_entry_says_ran(self):
        self.assertNotIn("test_in_process", self.affected(SCRIPTS + "leaf.py"))


class UnparsableTestHelpersTests(FixtureTreeCase):
    def setUp(self):
        super().setUp()
        write_file(os.path.join(self.root, "tests", "helpers.py"), "def read_shared(:\n")

    def test_any_change_means_the_full_suite(self):
        self.assertEqual(self.affected(SCRIPTS + "leaf.py"), affected_tests.FULL)


class UnparsableTestModuleTests(FixtureTreeCase):
    def setUp(self):
        super().setUp()
        write_file(os.path.join(self.root, "tests", "test_half_written.py"), "from helpers import read_shared\n\ndef test_x(:\n")

    def test_it_reaches_the_test_helpers_definitions_its_text_names(self):
        self.assertIn("test_half_written", self.affected(SCRIPTS + "shared.py"))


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


class ExecutedMapPathTests(TempCase):
    def setUp(self):
        super().setUp()
        self.repo = init_repo(self.path("repo"), with_origin=False)
        self.worktree = self.path("worktree")
        self.repo.git("worktree", "add", "-q", "-b", "feat", self.worktree)

    def test_a_worktree_keeps_its_executed_map_in_its_own_git_directory(self):
        expected = os.path.join(self.repo.path, ".git", "worktrees", "worktree", affected_tests.EXECUTED_MAP_FILE_NAME)
        self.assertEqual(affected_tests.executed_map_path(self.worktree), expected)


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
    "tests/test_errors.py": (
        RECORDED_PRELUDE
        + "class Errors(unittest.TestCase):\n    @classmethod\n    def setUpClass(cls):\n        raise RuntimeError\n\n    def test_runs(self):\n        ran.run()\n"
    ),
    "tests/test_interrupted.py": (
        RECORDED_PRELUDE + "class Interrupted(unittest.TestCase):\n    def test_interrupted(self):\n        ran.run()\n        raise KeyboardInterrupt\n"
    ),
}


class RecordedSuiteCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        temporary = os.path.realpath(tmp.name)
        cls.root = os.path.join(temporary, "repo")
        for path, text in RECORDED_SUITE.items():
            write_file(os.path.join(cls.root, path), text)
        cls.executed_map_file = os.path.join(temporary, "executed.json")

    @classmethod
    def run_recorded(cls, *modules):
        return affected_tests.run_tests(list(modules), cls.executed_map_file, cls.root, capture_output=True)

    def executed_map(self):
        return affected_tests.read_executed_map(self.executed_map_file)

    def entry(self, module):
        return self.executed_map()[module]


@unittest.skipUnless(hasattr(sys, "monitoring"), "recording needs sys.monitoring")
class RecordedRunCase(RecordedSuiteCase):
    pass


class RecordedRunTests(RecordedRunCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.run_recorded("test_runs", "test_runs_too", "test_imports", "test_class_setup")

    def test_a_module_that_runs_a_script_in_process_is_recorded_with_it(self):
        self.assertEqual(self.entry("test_runs"), {"ran"})

    def test_a_module_that_only_imports_scripts_is_recorded_with_none(self):
        self.assertEqual(self.entry("test_imports"), set())

    def test_a_script_an_earlier_module_ran_is_recorded_again_for_a_later_one(self):
        self.assertEqual(self.entry("test_runs_too"), {"ran"})

    def test_a_script_a_class_setup_runs_is_recorded_for_its_module(self):
        self.assertEqual(self.entry("test_class_setup"), {"idle"})


class RerecordedRunTests(RecordedRunCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        record_tests.write_executed_map(cls.executed_map_file, {"test_runs": {"idle"}, "test_imports": {"idle"}})
        cls.run_recorded("test_runs")

    def test_the_entry_of_a_module_it_ran_is_replaced(self):
        self.assertEqual(self.entry("test_runs"), {"ran"})

    def test_the_entry_of_a_module_it_did_not_run_stays(self):
        self.assertEqual(self.entry("test_imports"), {"idle"})


class RecordedRunStatusTests(RecordedRunCase):
    def test_a_passing_run_exits_with_success(self):
        self.assertEqual(self.run_recorded("test_runs"), 0)

    def test_a_failing_run_exits_with_failure(self):
        self.assertEqual(self.run_recorded("test_fails"), 1)


class FailedRunTests(RecordedRunCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        record_tests.write_executed_map(cls.executed_map_file, {"test_fails": {"idle"}})
        cls.run_recorded("test_fails", "test_errors", "test_runs")

    def test_a_module_with_a_failing_test_loses_its_stored_entry(self):
        self.assertNotIn("test_fails", self.executed_map())

    def test_a_module_whose_class_setup_errors_gets_no_entry(self):
        self.assertNotIn("test_errors", self.executed_map())

    def test_a_module_that_passed_in_the_same_run_is_recorded(self):
        self.assertEqual(self.entry("test_runs"), {"ran"})


class InterruptedRunTests(RecordedRunCase):
    def test_the_map_stays_as_it_was(self):
        record_tests.write_executed_map(self.executed_map_file, {"test_interrupted": {"idle"}})
        self.run_recorded("test_interrupted")
        self.assertEqual(self.executed_map(), {"test_interrupted": {"idle"}})


class UnreadableMapTests(TempCase):
    def read_with_warning(self, text):
        path = self.path("executed.json")
        write_file(path, text)
        with contextlib.redirect_stderr(io.StringIO()) as err:
            return affected_tests.read_executed_map(path), err.getvalue(), path

    def test_a_map_that_is_not_json_reads_as_empty_and_warns_with_its_file(self):
        executed_map, warning, path = self.read_with_warning("{not json")
        self.assertEqual(executed_map, {})
        self.assertIn(path, warning)

    def test_a_map_that_is_not_an_object_of_script_lists_reads_as_empty_and_warns(self):
        executed_map, warning, _ = self.read_with_warning('{"test_runs": "ran"}')
        self.assertEqual(executed_map, {})
        self.assertNotEqual(warning, "")

    def test_a_missing_map_reads_as_empty_silently(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(affected_tests.read_executed_map(self.path("missing.json")), {})
        self.assertEqual(err.getvalue(), "")

    def test_a_recorded_run_replaces_an_unreadable_map_without_warning(self):
        path = self.path("executed.json")
        write_file(path, "{not json")
        with contextlib.redirect_stderr(io.StringIO()) as err:
            record_tests.write_executed_map(path, {"test_runs": {"ran"}})
        self.assertEqual(err.getvalue(), "")
        self.assertEqual(affected_tests.read_executed_map(path), {"test_runs": {"ran"}})


class WriteExecutedMapTests(TempCase):
    def test_each_write_goes_through_a_temporary_file_of_its_own(self):
        path = self.path("executed.json")
        with mock.patch.object(record_tests.os, "replace", wraps=os.replace) as replace:
            record_tests.write_executed_map(path, {"test_runs": {"ran"}})
            record_tests.write_executed_map(path, {"test_imports": set()})
        first, second = (call.args[0] for call in replace.call_args_list)
        self.assertNotEqual(first, second)


class UnrecordedRunTests:
    """What a run that cannot record must do; each subclass's run_unrecorded says why it cannot."""

    def setUp(self):
        super().setUp()
        record_tests.write_executed_map(self.executed_map_file, {"test_imports": {"idle"}})

    def test_the_tests_run_without_recording(self):
        code, _ = self.run_unrecorded("test_fails")
        self.assertEqual(code, 1)

    def test_the_map_stays_as_it_was(self):
        self.run_unrecorded("test_runs")
        self.assertEqual(self.executed_map(), {"test_imports": {"idle"}})


class HeldToolIdTests(UnrecordedRunTests, RecordedRunCase):
    def setUp(self):
        super().setUp()
        patch(self, sys.monitoring, "use_tool_id", side_effect=ValueError)

    def run_unrecorded(self, *modules):
        """The exit code and error output of a run of modules in this process, so the run sees the patched tool id."""
        with contextlib.chdir(self.root), mock.patch.object(sys, "path", [os.path.join(self.root, "tests"), *sys.path]), mock.patch.dict(sys.modules):
            code, _, err = run_path_in_process(RECORD_TESTS, self.executed_map_file, *modules)
        return code, err

    def test_a_note_says_recording_was_skipped(self):
        _, err = self.run_unrecorded("test_runs")
        self.assertIn("running without recording", err)


WITHOUT_MONITORING = "import runpy, sys\nvars(sys).pop('monitoring', None)\nsys.argv = sys.argv[1:]\nrunpy.run_path(sys.argv[0], run_name='__main__')\n"


class MissingMonitoringTests(UnrecordedRunTests, RecordedSuiteCase):
    def run_unrecorded(self, *modules):
        """The exit code and error output of a run of modules in an interpreter without sys.monitoring.

        It runs in a child process because a recorded run of this suite needs sys.monitoring in its own."""
        command = [sys.executable, "-c", WITHOUT_MONITORING, RECORD_TESTS, self.executed_map_file, *modules]
        env = {**os.environ, "PYTHONPATH": os.path.join(self.root, "tests")}
        done = subprocess.run(command, cwd=self.root, env=env, capture_output=True, text=True)
        return done.returncode, done.stderr


class MainCase(unittest.TestCase):
    def setUp(self):
        self.changed_paths = patch(self, affected_tests, "changed_paths", return_value=["a changed path"])
        self.executed_map_path = patch(self, affected_tests, "executed_map_path", return_value="executed.json")
        self.read_executed_map = patch(self, affected_tests, "read_executed_map", return_value={"test_ids": {"ids"}})
        self.affected = patch(self, affected_tests, "affected", return_value=[])
        self.run_tests = patch(self, affected_tests, "run_tests", return_value=0)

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

    def test_the_changed_paths_are_mapped_with_the_executed_map(self):
        self.run_main()
        self.affected.assert_called_once_with(["a changed path"], executed_map={"test_ids": {"ids"}})

    def test_the_executed_map_is_read_from_its_path_in_the_git_directory(self):
        self.run_main()
        self.read_executed_map.assert_called_once_with("executed.json")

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
        self.run_tests.assert_called_once_with(["test_ids", "test_paths"], "executed.json")

    def test_run_runs_the_whole_suite_on_the_marker(self):
        self.affected.return_value = affected_tests.FULL
        self.run_main_exit_code("--run")
        self.run_tests.assert_called_once_with("FULL", "executed.json")

    def test_run_all_runs_the_whole_suite(self):
        self.run_main_exit_code("--run", "--all")
        self.run_tests.assert_called_once_with("FULL", "executed.json")

    def test_run_exits_with_a_passing_test_run_status(self):
        self.affected.return_value = ["test_ids"]
        self.assertEqual(self.run_main_exit_code("--run"), 0)

    def test_run_exits_with_a_failing_test_run_status(self):
        self.affected.return_value = ["test_ids"]
        self.run_tests.return_value = 1
        self.assertEqual(self.run_main_exit_code("--run"), 1)
