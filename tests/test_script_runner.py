import os
import sys
import warnings
from unittest import mock

from helpers import TempCase, run_path_in_process, run_script, write_file


class ScriptRunnerCase(TempCase):
    def run_body(self, body, *args, env=None):
        path = self.path("script.py")
        write_file(path, "import os, sys, warnings\n" + body)
        return run_path_in_process(path, *args, env=env)


class ExitCodeTests(ScriptRunnerCase):
    def test_a_normal_return_exits_0(self):
        self.assertEqual(self.run_body("print('hi')\n"), (0, "hi\n", ""))

    def test_sys_exit_with_a_number_exits_with_it(self):
        code, _, _ = self.run_body("sys.exit(3)\n")
        self.assertEqual(code, 3)

    def test_sys_exit_with_a_message_exits_1_with_the_message_on_stderr(self):
        self.assertEqual(self.run_body("sys.exit('went wrong')\n"), (1, "", "went wrong\n"))

    def test_an_uncaught_exception_exits_1_with_a_traceback_on_stderr(self):
        code, stdout, stderr = self.run_body("raise ValueError('boom')\n")
        self.assertEqual((code, stdout), (1, ""))
        self.assertIn("Traceback", stderr)
        self.assertIn("ValueError: boom", stderr)


class WarningTests(ScriptRunnerCase):
    def test_a_warning_a_fresh_interpreter_hides_stays_out_of_stderr(self):
        _, _, stderr = self.run_body("warnings.warn('leaked', ResourceWarning)\n")
        self.assertEqual(stderr, "")

    def test_a_warning_a_fresh_interpreter_shows_reaches_stderr(self):
        _, _, stderr = self.run_body("warnings.warn('shown', UserWarning)\n")
        self.assertIn("shown", stderr)


class IsolationTests(ScriptRunnerCase):
    def test_a_failing_run_leaves_the_callers_process_state_as_before(self):
        before = (list(sys.argv), list(sys.path), dict(os.environ), sys.stdout, sys.stderr, sys.stdin, list(warnings.filters))
        self.run_body(
            "sys.argv.append('x')\n"
            "sys.path.append('/nowhere')\n"
            "os.environ['LEAKED'] = '1'\n"
            "sys.stdout = sys.stderr = sys.stdin = None\n"
            "warnings.simplefilter('error')\n"
            "raise RuntimeError('boom')\n"
        )
        after = (list(sys.argv), list(sys.path), dict(os.environ), sys.stdout, sys.stderr, sys.stdin, list(warnings.filters))
        self.assertEqual(after, before)


class EnvironmentTests(ScriptRunnerCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ, {"CALLER_MARK": "kept"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_callers_environment_is_visible_by_default(self):
        _, stdout, _ = self.run_body("print(os.environ.get('CALLER_MARK'))\n")
        self.assertEqual(stdout, "kept\n")

    def test_env_replaces_the_environment_for_the_run(self):
        _, stdout, _ = self.run_body("print(os.environ.get('CALLER_MARK'), os.environ.get('GIVEN'))\n", env={"GIVEN": "1"})
        self.assertEqual(stdout, "None 1\n")


class StdinTests(ScriptRunnerCase):
    def test_the_script_reads_stdin_as_empty(self):
        _, stdout, _ = self.run_body("print(repr(sys.stdin.read()))\n")
        self.assertEqual(stdout, "''\n")


class HelpWidthTests(ScriptRunnerCase):
    HELP_SCRIPT = (
        "import argparse\n"
        "parser = argparse.ArgumentParser(prog='tool')\n"
        "parser.add_argument('--flag', help='" + "word " * 60 + "')\n"
        "parser.parse_args()\n"
    )

    def longest_help_line(self, **caller_env):
        with mock.patch.dict(os.environ, caller_env):
            _, stdout, _ = self.run_body(self.HELP_SCRIPT, "--help")
        return max(map(len, stdout.splitlines()))

    def test_help_wraps_at_80_columns_whatever_the_callers_width(self):
        self.assertLessEqual(self.longest_help_line(COLUMNS="200"), 80)

    def test_help_wraps_at_80_columns_when_env_replaces_the_environment(self):
        _, stdout, _ = self.run_body(self.HELP_SCRIPT, "--help", env={})
        self.assertLessEqual(max(map(len, stdout.splitlines())), 80)


class RunScriptTests(TempCase):
    def test_a_real_script_runs_by_name_and_returns_its_output(self):
        code, out = run_script("backlog", "--help")
        self.assertEqual(code, 0)
        self.assertIn("usage:", out)

    def test_a_refusal_returns_its_code_with_stderr_in_the_output(self):
        code, out = run_script("backlog")
        self.assertNotEqual(code, 0)
        self.assertIn("usage:", out)
