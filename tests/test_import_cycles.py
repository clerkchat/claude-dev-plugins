import os
import unittest

from helpers import ROOT, TempCase, write_file
import loading

affected_tests = loading.load_path(os.path.join(ROOT, "scripts", "affected-tests.py"))


def cycle_among(root):
    texts = affected_tests.script_texts(root)
    return affected_tests.import_cycle(affected_tests.script_imports(texts, set(texts)))


class PluginScriptsTest(unittest.TestCase):
    def test_scripts_import_each_other_without_a_cycle(self):
        cycle = cycle_among(ROOT)
        self.assertIsNone(cycle, " -> ".join(cycle or []))


class DetectorTest(TempCase):
    def test_names_the_scripts_of_a_cycle_through_a_load_in_a_function(self):
        scripts = os.path.join(self.tmp, affected_tests.SCRIPTS)
        write_file(os.path.join(scripts, "first.py"), "import second\n")
        write_file(os.path.join(scripts, "second.py"), "import json\n\ndef later():\n    return load_script('third-one.py')\n")
        write_file(os.path.join(scripts, "third-one.py"), "from first import value\n")
        self.assertEqual(cycle_among(self.tmp), ["first", "second", "third-one", "first"])

    def test_finds_no_cycle_in_scripts_that_only_import_downward(self):
        scripts = os.path.join(self.tmp, affected_tests.SCRIPTS)
        write_file(os.path.join(scripts, "top.py"), "import leaf\n")
        write_file(os.path.join(scripts, "leaf.py"), "VALUE = 1\n")
        self.assertIsNone(cycle_among(self.tmp))


if __name__ == "__main__":
    unittest.main()
