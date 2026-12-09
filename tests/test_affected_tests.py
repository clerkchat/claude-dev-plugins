import contextlib
import importlib.util
import io
import os
import unittest
from unittest import mock

from helpers import ROOT

SCRIPT = os.path.join(ROOT, "scripts", "affected-tests.py")
spec = importlib.util.spec_from_file_location("affected_tests", SCRIPT)
affected_tests = importlib.util.module_from_spec(spec)
spec.loader.exec_module(affected_tests)

SCRIPTS = "plugins/clerk-dev/scripts/"
SKILL = "plugins/clerk-dev/skills/pr-draft/SKILL.md"


def affected(*changed):
    return affected_tests.affected(list(changed), ROOT)


class ChangedTestModuleTests(unittest.TestCase):
    def test_a_changed_test_module_is_affected_itself(self):
        self.assertEqual(affected("tests/test_ids.py"), ["test_ids"])

    def test_a_deleted_test_module_is_not_affected(self):
        self.assertEqual(affected("tests/test_deleted_long_ago.py"), [])


class ChangedScriptTests(unittest.TestCase):
    def test_a_script_affects_the_modules_that_run_it(self):
        self.assertIn("test_spin_up", affected(SCRIPTS + "spin-up.py"))

    def test_a_script_leaves_unrelated_modules_out(self):
        self.assertNotIn("test_ids", affected(SCRIPTS + "spin-up.py"))

    def test_a_script_affects_the_modules_that_import_it(self):
        self.assertIn("test_ids", affected(SCRIPTS + "ids.py"))

    def test_a_script_affects_what_reaches_it_through_another_script(self):
        self.assertIn("markdown_text", affected_tests.script_closures(ROOT)["records"])
        self.assertLessEqual(set(affected(SCRIPTS + "records.py")), set(affected(SCRIPTS + "markdown_text.py")))

    def test_a_script_every_helper_user_imports_affects_every_such_module(self):
        self.assertIn("test_vocabulary", affected(SCRIPTS + "paths.py"))

    def test_a_module_that_reads_every_script_is_always_affected(self):
        self.assertIn("test_script_smoke", affected(SCRIPTS + "lens-mode.py"))


class ChangedMarkdownTests(unittest.TestCase):
    def test_a_skill_affects_the_modules_that_read_skill_text(self):
        self.assertEqual({"test_skill_text", "test_allowed_tools"} - set(affected(SKILL)), set())

    def test_a_skill_leaves_script_modules_out(self):
        self.assertNotIn("test_ids", affected(SKILL))

    def test_a_markdown_file_a_script_reads_affects_that_script_modules(self):
        self.assertIn("test_build_status", affected("plugins/clerk-dev/skills/pass/passes.md"))

    def test_an_agent_file_affects_the_modules_of_the_script_that_reads_agents(self):
        self.assertIn("test_lens_sections", affected("plugins/clerk-dev/agents/lens-credit.md"))


class UnmappedChangeTests(unittest.TestCase):
    def assert_full(self, path):
        self.assertEqual(affected(path), affected_tests.FULL)

    def test_the_test_helpers_mean_the_full_suite(self):
        self.assert_full("tests/helpers.py")

    def test_the_plugin_manifest_means_the_full_suite(self):
        self.assert_full("plugins/clerk-dev/.claude-plugin/plugin.json")

    def test_the_lint_config_means_the_full_suite(self):
        self.assert_full("ruff.toml")

    def test_a_new_kind_of_file_means_the_full_suite(self):
        self.assert_full("plugins/clerk-dev/skills/pr-draft/diagram.png")

    def test_one_unmapped_path_among_mapped_ones_means_the_full_suite(self):
        self.assert_full_among("tests/test_ids.py", "ruff.toml")

    def assert_full_among(self, *paths):
        self.assertEqual(affected(*paths), affected_tests.FULL)


class RepositoryFileTests(unittest.TestCase):
    def test_the_contributor_notes_affect_no_test(self):
        self.assertEqual(affected("CLAUDE.md"), [])

    def test_a_repository_script_affects_the_modules_that_name_it(self):
        self.assertIn("test_version", affected("scripts/bump-version.py"))

    def test_this_script_affects_its_own_tests(self):
        self.assertEqual(affected("scripts/affected-tests.py"), ["test_affected_tests"])


class MainTests(unittest.TestCase):
    def run_main(self, changed, *argv):
        out = io.StringIO()
        with mock.patch.object(affected_tests, "changed_paths", return_value=changed), contextlib.redirect_stdout(out):
            affected_tests.main(list(argv))
        return out.getvalue()

    def test_no_affecting_change_prints_an_empty_line(self):
        self.assertEqual(self.run_main(["CLAUDE.md"]), "\n")

    def test_modules_print_space_separated_on_one_line(self):
        self.assertEqual(self.run_main(["tests/test_ids.py", "tests/test_paths.py"]), "test_ids test_paths\n")

    def test_an_unmapped_change_prints_the_marker(self):
        self.assertEqual(self.run_main(["ruff.toml"]), "FULL\n")

    def test_run_with_no_affected_test_runs_nothing(self):
        with mock.patch.object(affected_tests, "run_tests") as run_tests:
            self.assertEqual(self.run_main(["CLAUDE.md"], "--run"), "no affected tests\n")
        run_tests.assert_not_called()

    def test_run_runs_the_whole_suite_on_the_marker(self):
        with mock.patch.object(affected_tests, "run_tests", return_value=0) as run_tests, self.assertRaises(SystemExit):
            self.run_main(["ruff.toml"], "--run")
        run_tests.assert_called_once_with("FULL")
