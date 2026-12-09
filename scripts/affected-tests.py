#!/usr/bin/env python3
"""List, or run, the test modules a change affects.

The revision is anything `git diff` takes: a revision (changes from it to the
working tree) or a range such as `6e0faf0..HEAD`. The default is the merge base
with main. Untracked files always count, except bytecode caches and `.DS_Store`.

Without --run it prints the module names on one line, empty when no test is
affected. When a change cannot be mapped (tests/helpers.py, plugin.json,
ruff.toml, a new kind of file) it prints FULL instead, meaning the whole suite.
With --run it runs the affected modules, or the whole suite on FULL, and exits
with the test run's status. --all takes the whole suite whatever changed.

A run records, per test module, the plugin scripts whose code ran in-process
during it, in a map in the worktree's git directory. A script change then
affects a recorded module only when its entry or its own text names the script;
a module the map has no entry for keeps the reach its imports give it.
"""

import argparse
import ast
import glob
import itertools
import json
import os
import re
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
SCRIPTS = "plugins/clerk-dev/scripts"
FULL = "FULL"
IGNORED = {"CLAUDE.md", ".git-blame-ignore-revs"}
GENERATED = {"__pycache__", ".DS_Store"}
EXECUTED_MAP = "affected-tests-executed.json"
RECORD_TO = "--record-to"
UNITTEST = "python -m unittest"
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)

IMPORT = re.compile(r"^\s*import ([\w, .]+)", re.M)
IMPORT_FROM = re.compile(r"^\s*from (\w+) import", re.M)
SCRIPT_CALL = re.compile(r"(?:load_script|run_script|run_ok|run_in_subprocess|run_in_process|script_path)\(\s*[\"']([\w-]+?)(?:\.py)?[\"']")
SCRIPT_FILE = re.compile(r"[\"']([\w-]+)\.py[\"']")
READS_ALL_SCRIPTS = re.compile(r"plugin_text_files|glob\.glob\(os\.path\.join\(SCRIPTS|listdir\(SCRIPTS")
READS_PLUGIN_TEXT = re.compile(r"\bPLUGIN\b|\bSKILLS\b|plugin_text_files|referring_files|\"plugins\"")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def stem(path):
    return os.path.splitext(os.path.basename(path))[0]


def is_script(path):
    return os.path.dirname(path) == SCRIPTS and path.endswith(".py")


def script_texts(root):
    return {stem(path): read(path) for path in glob.glob(os.path.join(root, SCRIPTS, "*.py"))}


def referenced_scripts(text, known):
    imported = {word.split()[0] for statement in IMPORT.findall(text) for word in statement.split(",") if word.strip()}
    imported |= set(IMPORT_FROM.findall(text))
    named = set(SCRIPT_CALL.findall(text)) | set(SCRIPT_FILE.findall(text))
    return (imported | named) & known


def transitive(direct):
    """Each name mapped to itself and every name it reaches through `direct`, followed to a fixed point."""
    closures = {}
    for name in direct:
        reached, pending = {name}, [name]
        while pending:
            for dependency in direct[pending.pop()] - reached:
                reached.add(dependency)
                pending.append(dependency)
        closures[name] = reached
    return closures


def script_closures(texts, known):
    """Each known script mapped to itself and every script it reaches through imports; a known script without text reaches only itself."""
    return transitive({name: referenced_scripts(texts.get(name, ""), known) - {name} for name in known})


def defined_names(node):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return {node.name}
    if isinstance(node, ast.Assign):
        return {name.id for target in node.targets for name in ast.walk(target) if isinstance(name, ast.Name)}
    return set()


def bound_in(function):
    """A function's parameters and the names it assigns, leaving out those of the functions nested in it."""
    bound, pending = set(), list(ast.iter_child_nodes(function))
    while pending:
        node = pending.pop()
        if isinstance(node, ast.arg):
            bound.add(node.arg)
        elif isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            bound.add(node.id)
        if not isinstance(node, FUNCTIONS):
            pending.extend(ast.iter_child_nodes(node))
    return bound


def read_names(node):
    """The names node reads from outside the functions within it, so a parameter or local variable named like a script reaches nothing."""
    if isinstance(node, ast.Name):
        return {node.id} if isinstance(node.ctx, ast.Load) else set()
    names = set().union(*(read_names(child) for child in ast.iter_child_nodes(node)))
    return names - bound_in(node) if isinstance(node, FUNCTIONS) else names


def definition_scripts(text, known):
    """Each top-level definition of a support module mapped to the scripts it reaches, directly or through the other definitions it names.

    The module's own imports reach nothing until a definition names what they bind."""
    tree = ast.parse(text)
    segments, mentioned = {}, {}
    for node in tree.body:
        for name in defined_names(node):
            segments.setdefault(name, []).append(node)
            mentioned.setdefault(name, set()).update(read_names(node))
    own_scripts = {
        name: set().union(*(referenced_scripts(ast.get_source_segment(text, node), known) for node in nodes)) | (mentioned[name] & known)
        for name, nodes in segments.items()
    }
    closures = transitive({name: (mentioned[name] & set(segments)) - {name} for name in segments})
    return {name: set().union(*(own_scripts[reached] for reached in closures[name])) for name in segments}


def names_from_module(text, module):
    """The names a test module takes from a support module, by `from module import name` or `module.name`."""
    names = set()
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.ImportFrom) and node.module == module:
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == module:
            names.add(node.attr)
    return names


class TestModule:
    def __init__(self, name, text, closures, helpers_reach, executed=None):
        self.name = name
        self.text = text
        named = referenced_scripts(text, set(closures))
        if executed is None:
            named |= set().union(*(helpers_reach.get(used, set()) for used in names_from_module(text, "helpers")))
            self.reached = set().union(*(closures[script] for script in named))
        else:
            self.reached = named | executed
        self.reads_all_scripts = bool(READS_ALL_SCRIPTS.search(text))
        self.reads_plugin_text = bool(READS_PLUGIN_TEXT.search(text))

    def reaches(self, script):
        return self.reads_all_scripts or script in self.reached


def test_modules(root, closures, executed):
    helpers_reach = definition_scripts(read(os.path.join(root, "tests", "helpers.py")), set(closures))
    paths = sorted(glob.glob(os.path.join(root, "tests", "test_*.py")))
    return [TestModule(stem(path), read(path), closures, helpers_reach, executed.get(stem(path))) for path in paths]


def reads_file(script_text, path):
    """Whether a script names the Markdown file, or the agents directory it lives in."""
    return os.path.basename(path) in script_text or ("/agents/" in path and '"agents"' in script_text)


def affected(changed, root=ROOT, executed=None):
    """Names of the test modules the changed paths (relative to root) affect, or FULL when a path cannot be mapped.

    executed is the recorded map, each test module to the scripts that ran in-process during it."""
    texts = script_texts(root)
    removed = {stem(path) for path in changed if is_script(path) and stem(path) not in texts}
    closures = script_closures(texts, set(texts) | removed)
    modules = test_modules(root, closures, executed or {})
    names = set()
    for path in changed:
        parts = path.split("/")
        if path in IGNORED or GENERATED & set(parts):
            continue
        elif parts[0] == "tests" and len(parts) == 2 and path.endswith(".py") and stem(path).startswith("test_"):
            if os.path.exists(os.path.join(root, path)):
                names.add(stem(path))
        elif is_script(path):
            names |= {module.name for module in modules if module.reaches(stem(path))}
        elif path == "README.md" or (parts[0] == "plugins" and path.endswith(".md")):
            names |= {module.name for module in modules if module.reads_plugin_text}
            readers = {name for name, text in texts.items() if reads_file(text, path)}
            names |= {module.name for module in modules if any(module.reaches(script) for script in readers)}
        elif parts[0] in ("scripts", ".githooks") and len(parts) == 2:
            mention = os.path.basename(path) if parts[0] == "scripts" else parts[0]
            names |= {module.name for module in modules if mention in module.text}
        else:
            return FULL
    return sorted(names)


def git_lines(root, *args):
    done = subprocess.run(["git", "-C", root, *args], capture_output=True, text=True)
    if done.returncode != 0:
        sys.exit(f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout.splitlines()


def changed_paths(rev=None, root=ROOT):
    rev = rev or git_lines(root, "merge-base", "HEAD", "main")[0]
    return sorted({*git_lines(root, "diff", "--name-only", "--no-renames", rev), *git_lines(root, "ls-files", "--others", "--exclude-standard")})


def executed_map_path(root=ROOT):
    return os.path.join(git_lines(root, "rev-parse", "--absolute-git-dir")[0], EXECUTED_MAP)


def is_script_map(value):
    return isinstance(value, dict) and all(isinstance(scripts, list) and all(isinstance(script, str) for script in scripts) for scripts in value.values())


def stored_executed(path):
    """The recorded map at path, each test module to the set of scripts it ran; empty when nothing was recorded. Raises ValueError when the file is not a map."""
    try:
        with open(path, encoding="utf-8") as f:
            recorded = json.load(f)
    except FileNotFoundError:
        return {}
    if not is_script_map(recorded):
        raise ValueError(path)
    return {module: set(scripts) for module, scripts in recorded.items()}


def read_executed(path):
    """The recorded map at path, or empty with a warning when it cannot be read."""
    try:
        return stored_executed(path)
    except ValueError:
        print(f"affected-tests: ignoring unreadable map {path}; a recorded run replaces it", file=sys.stderr)
        return {}


def write_executed(path, recorded):
    """Merges recorded into the map at path: the recorded modules' entries replace theirs, the others stay. An unreadable map is replaced."""
    try:
        stored = stored_executed(path)
    except ValueError:
        stored = {}
    executed = {**stored, **recorded}
    partial = path + ".partial"
    with open(partial, "w", encoding="utf-8") as f:
        json.dump({module: sorted(scripts) for module, scripts in executed.items()}, f, indent=2, sort_keys=True)
        f.write("\n")
    os.replace(partial, path)


def tests_in(suite):
    for test in suite:
        if isinstance(test, unittest.BaseTestSuite):
            yield from tests_in(test)
        else:
            yield test


class ScriptRecorder:
    """Collects, per test module, the scripts in scripts_dir whose code runs while the module's tests run."""

    def __init__(self, scripts_dir):
        self.scripts_dir = scripts_dir
        self.executed = {}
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
            self.current.add(stem(code.co_filename))
        return sys.monitoring.DISABLE

    def enter(self, module):
        self.current = self.executed.setdefault(module, set())
        # Code an earlier module ran is disabled until events restart, and this module must see it start again.
        sys.monitoring.restart_events()

    def by_module(self, suite):
        modules = itertools.groupby(tests_in(suite), key=lambda test: type(test).__module__)
        return unittest.TestSuite(ModuleSuite(self, module, tests) for module, tests in modules)


class ModuleSuite(unittest.TestSuite):
    # The module is entered as its suite starts, not in startTest, so its setUpModule and setUpClass count for it.
    def __init__(self, recorder, module, tests):
        super().__init__(tests)
        self.recorder = recorder
        self.module = module

    def run(self, result, debug=False):
        self.recorder.enter(self.module)
        return super().run(result, debug)


class RecordingProgram(unittest.TestProgram):
    def __init__(self, recorder, argv):
        self.recorder = recorder
        super().__init__(module=None, argv=argv)

    def createTests(self, *args, **keywords):
        super().createTests(*args, **keywords)
        self.test = self.recorder.by_module(self.test)


def record_tests(executed_map, unittest_args):
    """Runs and exits as `python -m unittest <unittest_args>` does, merging what each module ran into the map when sys.monitoring can record it."""
    argv = [UNITTEST, *unittest_args]
    recorder = ScriptRecorder(os.path.join(os.getcwd(), SCRIPTS))
    if not hasattr(sys, "monitoring") or not recorder.start():
        return unittest.main(module=None, argv=argv)
    try:
        RecordingProgram(recorder, argv)
    except SystemExit:
        # Not on an interrupt, which would leave the last module's entry short.
        write_executed(executed_map, recorder.executed)
        raise


def run_tests(modules, root=ROOT, executed_map=None, capture_output=False):
    arguments = ["discover", "tests"] if modules == FULL else modules
    command = [sys.executable, os.path.realpath(__file__), RECORD_TO, executed_map or executed_map_path(root), *arguments, "-q"]
    env = {**os.environ, "PYTHONPATH": os.path.join(root, "tests")}
    return subprocess.run(command, cwd=root, env=env, capture_output=capture_output).returncode


def main(argv):
    if argv[:1] == [RECORD_TO]:
        return record_tests(argv[1], argv[2:])
    parser = argparse.ArgumentParser(prog="affected-tests.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("rev", nargs="?")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args(argv)
    modules = FULL if args.all else affected(changed_paths(args.rev), executed=read_executed(executed_map_path()))
    if not args.run:
        print(modules if modules == FULL else " ".join(modules))
    elif modules:
        sys.exit(run_tests(modules))
    else:
        print("no affected tests")


if __name__ == "__main__":
    main(sys.argv[1:])
