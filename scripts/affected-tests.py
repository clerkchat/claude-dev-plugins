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

A run records, per test module whose tests all passed, the plugin scripts whose
code ran in-process during it, in the executed map in the worktree's git
directory. A script change then affects a recorded module when its entry or its
own text names the script, or when a script the module names by file or through
a script runner imports it, since such a script may run in a subprocess where
nothing records it. A module the executed map has no entry for keeps the reach
its imports give it.
"""

import argparse
import ast
import glob
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
SCRIPTS = "plugins/clerk-dev/scripts"
FULL = "FULL"
IGNORED = {"CLAUDE.md", ".git-blame-ignore-revs"}
GENERATED = {"__pycache__", ".DS_Store"}
EXECUTED_MAP_FILE_NAME = "affected-tests-executed.json"
RECORD_TESTS = os.path.join(os.path.dirname(os.path.realpath(__file__)), "record-tests.py")
FUNCTION_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)

IMPORT = re.compile(r"^\s*import ([\w, .]+)", re.M)
IMPORT_FROM = re.compile(r"^\s*from (\w+) import", re.M)
SCRIPT_CALL = re.compile(r"(?:load_script|run_script|run_ok|run_in_subprocess|run_in_process|script_path)\(\s*[\"']([\w-]+?)(?:\.py)?[\"']")
SCRIPT_FILE = re.compile(r"[\"']([\w-]+)\.py[\"']")
SUBPROCESS_SCRIPT = re.compile(r"(?:run_in_subprocess|script_path)\(\s*[\"']([\w-]+?)(?:\.py)?[\"']|join\(SCRIPTS,\s*[\"']([\w-]+)\.py[\"']")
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


def program_scripts(text):
    """The scripts a text names by file or through a script runner."""
    return set(SCRIPT_CALL.findall(text)) | set(SCRIPT_FILE.findall(text))


def subprocess_scripts(text):
    """The scripts a test module runs in a child process, where the recorder cannot see what they import."""
    return {name for match in SUBPROCESS_SCRIPT.findall(text) for name in match if name}


def referenced_scripts(text, known):
    imported = {word.split()[0] for statement in IMPORT.findall(text) for word in statement.split(",") if word.strip()}
    imported |= set(IMPORT_FROM.findall(text))
    return (imported | program_scripts(text)) & known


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


def script_imports(texts, known):
    """Each known script mapped to the other scripts it imports, at top level or inside a function, or loads by name; a known script without text imports none."""
    return {name: referenced_scripts(texts.get(name, ""), known) - {name} for name in known}


def script_closures(texts, known):
    """Each known script mapped to itself and every script it reaches through imports; a known script without text reaches only itself."""
    return transitive(script_imports(texts, known))


def import_cycle(imports):
    """The names of one cycle in imports, the first repeated at the end (["a", "b", "a"]), or None when there is none."""
    finished, path = set(), []

    def visit(name):
        if name in path:
            return path[path.index(name) :] + [name]
        if name in finished:
            return None
        path.append(name)
        for dependency in sorted(imports[name]):
            cycle = visit(dependency)
            if cycle:
                return cycle
        path.pop()
        finished.add(name)
        return None

    return next(filter(None, map(visit, sorted(imports))), None)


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
        if not isinstance(node, FUNCTION_NODES):
            pending.extend(ast.iter_child_nodes(node))
    return bound


def read_names(node):
    """The names node reads from outside the functions within it, so a parameter or local variable named like a script reaches nothing."""
    if isinstance(node, ast.Name):
        return {node.id} if isinstance(node.ctx, ast.Load) else set()
    names = set().union(*(read_names(child) for child in ast.iter_child_nodes(node)))
    return names - bound_in(node) if isinstance(node, FUNCTION_NODES) else names


def definition_scripts(text, known, filename):
    """Each top-level definition of a support module mapped to the scripts it reaches, directly or through the other definitions it names.

    The module's own imports reach nothing until a definition names what they bind."""
    tree = ast.parse(text, filename)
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


def names_from_helpers(text, filename):
    """The names a test module takes from the test helpers, by `from helpers import name` or `helpers.name`; every word of its text when it does not parse."""
    try:
        tree = ast.parse(text, filename)
    except SyntaxError:
        return set(re.findall(r"\w+", text))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "helpers":
            names |= {alias.name for alias in node.names}
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "helpers":
            names.add(node.attr)
    return names


def reach_of(scripts, closures):
    return set().union(*(closures[script] for script in scripts))


def imported_reach(path, text, closures, helpers_reach):
    """The scripts a test module reaches through what it imports or names, and through the test helpers' definitions it names."""
    named = referenced_scripts(text, set(closures))
    named |= set().union(*(helpers_reach.get(used, set()) for used in names_from_helpers(text, path)))
    return reach_of(named, closures)


def recorded_reach(text, closures, ran_scripts):
    """The scripts a test module imports or names, those its entry in the executed map says it ran, and those the scripts it runs in a child process reach."""
    known = set(closures)
    return referenced_scripts(text, known) | ran_scripts | reach_of(subprocess_scripts(text) & known, closures)


class TestModule:
    def __init__(self, name, text, reached):
        self.name = name
        self.text = text
        self.reached = reached
        self.reads_all_scripts = bool(READS_ALL_SCRIPTS.search(text))
        self.reads_plugin_text = bool(READS_PLUGIN_TEXT.search(text))

    def reaches(self, script):
        return self.reads_all_scripts or script in self.reached


def test_helpers_reach(root, known):
    path = os.path.join(root, "tests", "helpers.py")
    return definition_scripts(read(path), known, path)


def test_modules(root, closures, helpers_reach, executed_map):
    modules = []
    for path in sorted(glob.glob(os.path.join(root, "tests", "test_*.py"))):
        name, text = stem(path), read(path)
        if name in executed_map:
            reached = recorded_reach(text, closures, executed_map[name])
        else:
            reached = imported_reach(path, text, closures, helpers_reach)
        modules.append(TestModule(name, text, reached))
    return modules


def reads_file(script_text, path):
    """Whether a script names the Markdown file, or the agents directory it lives in."""
    return os.path.basename(path) in script_text or ("/agents/" in path and '"agents"' in script_text)


def affected(changed, root=ROOT, executed_map=None):
    """Names of the test modules the changed paths (relative to root) affect, or FULL when a path cannot be mapped or the test helpers do not parse.

    executed_map maps each recorded test module to the scripts that ran in-process during it."""
    texts = script_texts(root)
    removed = {stem(path) for path in changed if is_script(path) and stem(path) not in texts}
    closures = script_closures(texts, set(texts) | removed)
    try:
        helpers_reach = test_helpers_reach(root, set(closures))
    except SyntaxError:
        return FULL
    modules = test_modules(root, closures, helpers_reach, executed_map or {})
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
    return os.path.join(git_lines(root, "rev-parse", "--absolute-git-dir")[0], EXECUTED_MAP_FILE_NAME)


def is_executed_map(value):
    return isinstance(value, dict) and all(isinstance(scripts, list) and all(isinstance(script, str) for script in scripts) for scripts in value.values())


def load_executed_map_or_raise(executed_map_file):
    """The executed map stored at executed_map_file, each test module to the set of scripts it ran; empty when nothing was recorded. Raises ValueError when the file is not an executed map."""
    try:
        with open(executed_map_file, encoding="utf-8") as f:
            stored = json.load(f)
    except FileNotFoundError:
        return {}
    if not is_executed_map(stored):
        raise ValueError(executed_map_file)
    return {module: set(scripts) for module, scripts in stored.items()}


def read_executed_map(executed_map_file, warn=True):
    """The executed map stored at executed_map_file, or empty when it cannot be read, with a warning unless warn is false."""
    try:
        return load_executed_map_or_raise(executed_map_file)
    except ValueError:
        if warn:
            print(f"affected-tests: ignoring unreadable map {executed_map_file}; a recorded run replaces it", file=sys.stderr)
        return {}


def run_tests(modules, executed_map_file, root=ROOT, capture_output=False):
    arguments = ["discover", "tests"] if modules == FULL else modules
    command = [sys.executable, RECORD_TESTS, executed_map_file, *arguments, "-q"]
    env = {**os.environ, "PYTHONPATH": os.path.join(root, "tests")}
    return subprocess.run(command, cwd=root, env=env, capture_output=capture_output).returncode


def main(argv):
    parser = argparse.ArgumentParser(prog="affected-tests.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("rev", nargs="?")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args(argv)
    executed_map_file = executed_map_path()
    modules = FULL if args.all else affected(changed_paths(args.rev), executed_map=read_executed_map(executed_map_file))
    if not args.run:
        print(modules if modules == FULL else " ".join(modules))
    elif modules:
        sys.exit(run_tests(modules, executed_map_file))
    else:
        print("no affected tests")


if __name__ == "__main__":
    main(sys.argv[1:])
