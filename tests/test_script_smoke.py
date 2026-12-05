import glob
import os
import re
import tempfile
import unittest

from helpers import SCRIPTS, run_in_subprocess, run_python

LOAD_TOP_LEVEL = "import os, runpy, sys; sys.path.insert(0, os.path.dirname(sys.argv[1])); runpy.run_path(sys.argv[1], run_name='smoke')"


def script_texts():
    for path in sorted(glob.glob(os.path.join(SCRIPTS, "*.py"))):
        with open(path, encoding="utf-8") as f:
            yield os.path.basename(path)[: -len(".py")], f.read()


def has_main_guard(text):
    return re.search(r"^if __name__ == .__main__.", text, re.M)


def main_scripts():
    return [name for name, text in script_texts() if has_main_guard(text)]


def command_line_scripts():
    return [name for name, text in script_texts() if has_main_guard(text) and re.search(r"^import .*\bargparse\b", text, re.M)]


class MainScriptsCase(unittest.TestCase):
    def setUp(self):
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        self.outside = outside.name

    def test_there_are_scripts_to_load(self):
        self.assertTrue(main_scripts())

    def test_each_loads_its_top_level_in_a_fresh_interpreter(self):
        for name in main_scripts():
            with self.subTest(script=name):
                code, _, stderr = run_python("-c", LOAD_TOP_LEVEL, os.path.join(SCRIPTS, name + ".py"), cwd=self.outside)
                self.assertEqual(code, 0, stderr)


class CommandLineScriptsCase(unittest.TestCase):
    def test_there_are_scripts_to_start(self):
        self.assertTrue(command_line_scripts())

    def test_each_starts_in_a_fresh_interpreter_and_prints_its_usage(self):
        for name in command_line_scripts():
            with self.subTest(script=name):
                code, stdout, stderr = run_in_subprocess(name, "--help")
                self.assertEqual(code, 0, stderr)
                self.assertTrue(stdout.startswith(f"usage: {name}.py"), stdout + stderr)


if __name__ == "__main__":
    unittest.main()
