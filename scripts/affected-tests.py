#!/usr/bin/env python3
"""List, or run, the test modules a change affects.

The revision is anything `git diff` takes: a revision (changes from it to the
working tree) or a range such as `6e0faf0..HEAD`. The default is the merge base
with main. Untracked files always count, except bytecode caches and `.DS_Store`.

Without --run it prints the module names on one line, empty when no test is
affected. When a change cannot be mapped (tests/helpers.py, plugin.json,
ruff.toml, a new kind of file) it prints FULL instead, meaning the whole suite.
With --run it runs the affected modules, or the whole suite on FULL, and exits
with the test run's status.
"""

import argparse
import ast
import glob
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
SCRIPTS = "plugins/clerk-dev/scripts"
FULL = "FULL"
IGNORED = {"CLAUDE.md", ".git-blame-ignore-revs"}
GENERATED = {"__pycache__", ".DS_Store"}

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


def definition_scripts(text, known):
    """Each top-level definition of a support module mapped to the scripts it reaches, directly or through the other definitions it names.

    The module's own imports reach nothing until a definition names what they bind."""
    tree = ast.parse(text)
    segments, mentioned = {}, {}
    for node in tree.body:
        for name in defined_names(node):
            segments.setdefault(name, []).append(node)
            mentioned.setdefault(name, set()).update(child.id for child in ast.walk(node) if isinstance(child, ast.Name))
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
    def __init__(self, name, text, closures, helpers_reach):
        self.name = name
        self.text = text
        scripts = referenced_scripts(text, set(closures)).union(*(helpers_reach.get(used, set()) for used in names_from_module(text, "helpers")))
        self.reached = set().union(*(closures[script] for script in scripts))
        self.reads_all_scripts = bool(READS_ALL_SCRIPTS.search(text))
        self.reads_plugin_text = bool(READS_PLUGIN_TEXT.search(text))

    def reaches(self, script):
        return self.reads_all_scripts or script in self.reached


def test_modules(root, closures):
    helpers_reach = definition_scripts(read(os.path.join(root, "tests", "helpers.py")), set(closures))
    return [TestModule(stem(path), read(path), closures, helpers_reach) for path in sorted(glob.glob(os.path.join(root, "tests", "test_*.py")))]


def reads_file(script_text, path):
    """Whether a script names the Markdown file, or the agents directory it lives in."""
    return os.path.basename(path) in script_text or ("/agents/" in path and '"agents"' in script_text)


def affected(changed, root=ROOT):
    """Names of the test modules the changed paths (relative to root) affect, or FULL when a path cannot be mapped."""
    texts = script_texts(root)
    removed = {stem(path) for path in changed if is_script(path) and stem(path) not in texts}
    closures = script_closures(texts, set(texts) | removed)
    modules = test_modules(root, closures)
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


def run_tests(modules):
    arguments = ["discover", "tests"] if modules == FULL else modules
    env = {**os.environ, "PYTHONPATH": os.path.join(ROOT, "tests")}
    return subprocess.run([sys.executable, "-m", "unittest", *arguments, "-q"], cwd=ROOT, env=env).returncode


def main(argv):
    parser = argparse.ArgumentParser(prog="affected-tests.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("rev", nargs="?")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args(argv)
    modules = affected(changed_paths(args.rev))
    if not args.run:
        print(modules if modules == FULL else " ".join(modules))
    elif modules:
        sys.exit(run_tests(modules))
    else:
        print("no affected tests")


if __name__ == "__main__":
    main(sys.argv[1:])
