#!/usr/bin/env python3
"""Run tests as `python -m unittest <unittest_args>` does, recording what they ran.

Each test module's entry in the executed map at executed_map_file becomes the
plugin scripts whose code ran in-process during it, and the entries of modules
this run did not reach stay. A module with a failure or an error loses its
entry, so it is selected again by the reach of its imports. Without
sys.monitoring, or while another tool holds its coverage tool id, the tests run
and the map stays as it was.
affected-tests.py --run runs its tests through this script.
"""

import argparse
import importlib.util
import itertools
import json
import os
import sys
import tempfile
import unittest

UNITTEST = "python -m unittest"

affected_tests_spec = importlib.util.spec_from_file_location("affected_tests", os.path.join(os.path.dirname(os.path.realpath(__file__)), "affected-tests.py"))
affected_tests = importlib.util.module_from_spec(affected_tests_spec)
affected_tests_spec.loader.exec_module(affected_tests)


def write_executed_map(executed_map_file, executed_map, failed_modules=frozenset()):
    """Merges executed_map into the one stored at executed_map_file: its modules' entries replace theirs, failed_modules lose theirs, the others stay. An unreadable stored map is replaced."""
    merged = {**affected_tests.read_executed_map(executed_map_file, warn=False), **executed_map}
    kept = {module: sorted(scripts) for module, scripts in merged.items() if module not in failed_modules}
    directory, file_name = os.path.split(executed_map_file)
    # A name of its own, so two runs finishing together cannot write into one file or rename it from under each other.
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=directory, prefix=file_name + ".", suffix=".partial", delete=False) as f:
        json.dump(kept, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(f.name, executed_map_file)


def tests_in(suite):
    for test in suite:
        if isinstance(test, unittest.BaseTestSuite):
            yield from tests_in(test)
        else:
            yield test


class ScriptRecorder:
    """Collects, per test module, the scripts in scripts_dir whose code runs while the module's tests run, and the modules that had a failure or an error."""

    def __init__(self, scripts_dir):
        self.scripts_dir = scripts_dir
        self.executed_map = {}
        self.failed_modules = set()
        self.current = None

    def start(self):
        """Whether recording began; false when another tool holds the coverage tool id."""
        monitoring = sys.monitoring
        try:
            monitoring.use_tool_id(monitoring.COVERAGE_ID, "affected-tests")
        except ValueError:
            print("affected-tests: sys.monitoring is held by another tool; running without recording", file=sys.stderr)
            return False
        monitoring.register_callback(monitoring.COVERAGE_ID, monitoring.events.PY_START, self.code_started)
        monitoring.set_events(monitoring.COVERAGE_ID, monitoring.events.PY_START)
        return True

    def code_started(self, code, instruction_offset):
        if self.current is not None and os.path.dirname(code.co_filename) == self.scripts_dir:
            self.current.add(affected_tests.stem(code.co_filename))
        return sys.monitoring.DISABLE

    def enter(self, module):
        self.current = self.executed_map.setdefault(module, set())
        # Code an earlier module ran is disabled until events restart, and this module must see it start again.
        sys.monitoring.restart_events()

    def by_module(self, suite):
        modules = itertools.groupby(tests_in(suite), key=lambda test: type(test).__module__)
        return unittest.TestSuite(ModuleSuite(self, module, tests) for module, tests in modules)


def problem_count(result):
    return len(result.failures) + len(result.errors)


class ModuleSuite(unittest.TestSuite):
    # The module is entered as its suite starts, not in startTest, so its setUpModule and setUpClass count for it.
    def __init__(self, recorder, module, tests):
        super().__init__(tests)
        self.recorder = recorder
        self.module = module

    def run(self, result, debug=False):
        self.recorder.enter(self.module)
        problems_before = problem_count(result)
        super().run(result, debug)
        if problem_count(result) > problems_before:
            self.recorder.failed_modules.add(self.module)
        return result


class RecordingProgram(unittest.TestProgram):
    def __init__(self, recorder, argv):
        self.recorder = recorder
        super().__init__(module=None, argv=argv)

    def createTests(self, *args, **keywords):
        super().createTests(*args, **keywords)
        self.test = self.recorder.by_module(self.test)


def run_unittest_recording(executed_map_file, unittest_args):
    """Runs and exits as `python -m unittest <unittest_args>` does, merging what each module ran into the executed map at executed_map_file when sys.monitoring can record it."""
    argv = [UNITTEST, *unittest_args]
    recorder = ScriptRecorder(os.path.join(os.getcwd(), affected_tests.SCRIPTS))
    if not hasattr(sys, "monitoring") or not recorder.start():
        return unittest.main(module=None, argv=argv)
    try:
        RecordingProgram(recorder, argv)
    except SystemExit:
        # Not on an interrupt, which would leave the last module's entry short.
        write_executed_map(executed_map_file, recorder.executed_map, recorder.failed_modules)
        raise


def main(argv):
    parser = argparse.ArgumentParser(prog="record-tests.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("executed_map_file")
    parser.add_argument("unittest_args", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    run_unittest_recording(args.executed_map_file, args.unittest_args)


if __name__ == "__main__":
    main(sys.argv[1:])
