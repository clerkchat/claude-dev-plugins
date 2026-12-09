#!/usr/bin/env python3
"""List, or run, the test modules a change affects.

usage: affected-tests.py [--run] [<rev>]

<rev> is anything `git diff` takes: a revision (changes from it to the working
tree) or a range such as `6e0faf0..HEAD`. The default is the merge base with
main. Untracked files always count.

Without --run it prints the module names on one line, empty when no test is
affected. When a change cannot be mapped (tests/helpers.py, plugin.json,
ruff.toml, a new kind of file) it prints FULL instead, meaning the whole suite.
With --run it runs the affected modules, or the whole suite on FULL, and exits
with the test run's status.
"""

import glob
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
PLUGIN = os.path.join(ROOT, "plugins", "clerk-dev")
FULL = "FULL"
HELPERS = "helpers"
IGNORED = {"CLAUDE.md", ".git-blame-ignore-revs"}

IMPORT = re.compile(r"^\s*import ([\w, .]+)", re.M)
IMPORT_FROM = re.compile(r"^\s*from (\w+) import", re.M)
SCRIPT_CALL = re.compile(r"(?:load_script|run_script|run_ok|run_in_subprocess|run_in_process|script_path)\(\s*[\"']([\w-]+?)(?:\.py)?[\"']")
SCRIPT_FILE = re.compile(r"[\"']([\w-]+)\.py[\"']")
READS_ALL_SCRIPTS = re.compile(r"plugin_text_files|glob\.glob\(os\.path\.join\(SCRIPTS|listdir\(SCRIPTS")
READS_PLUGIN_TEXT = re.compile(r"\bPLUGIN\b|\bSKILLS\b|plugin_text_files|referring_files|\"plugins\"")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def script_names(root):
    return {os.path.basename(path)[: -len(".py")] for path in glob.glob(os.path.join(root, "plugins", "clerk-dev", "scripts", "*.py"))}


def referenced_scripts(text, known):
    imported = {word.split()[0] for statement in IMPORT.findall(text) for word in statement.split(",") if word.strip()}
    imported |= set(IMPORT_FROM.findall(text))
    named = set(SCRIPT_CALL.findall(text)) | set(SCRIPT_FILE.findall(text))
    return (imported | named) & known


def script_closures(root):
    """Each script mapped to itself and every script it reaches through imports."""
    known = script_names(root)
    direct = {name: referenced_scripts(read(os.path.join(root, "plugins", "clerk-dev", "scripts", name + ".py")), known) - {name} for name in known}
    closures = {}
    for name in known:
        reached, pending = {name}, [name]
        while pending:
            for dependency in direct[pending.pop()] - reached:
                reached.add(dependency)
                pending.append(dependency)
        closures[name] = reached
    return closures


class TestModule:
    def __init__(self, name, text, closures):
        self.name = name
        self.text = text
        known = set(closures)
        self.scripts = referenced_scripts(text, known)
        self.reads_all_scripts = bool(READS_ALL_SCRIPTS.search(text))
        self.reads_plugin_text = bool(READS_PLUGIN_TEXT.search(text))
        self.uses_helpers = bool(re.search(r"^\s*(?:import helpers|from helpers import)", text, re.M))
        self.closures = closures

    def reaches(self, script, helpers):
        scripts = self.scripts | (helpers.scripts if self.uses_helpers else set())
        return self.reads_all_scripts or any(script in self.closures[name] for name in scripts)


def test_modules(root, closures):
    modules = [TestModule(os.path.basename(path)[: -len(".py")], read(path), closures) for path in sorted(glob.glob(os.path.join(root, "tests", "test_*.py")))]
    helpers = TestModule(HELPERS, read(os.path.join(root, "tests", HELPERS + ".py")), closures)
    return modules, helpers


def reads_file(script_text, path):
    """Whether a script names the Markdown file, or the agents directory it lives in."""
    return os.path.basename(path) in script_text or ("/agents/" in path and '"agents"' in script_text)


def affected(changed, root=ROOT):
    """Names of the test modules the changed paths (relative to root) affect, or FULL when a path cannot be mapped."""
    closures = script_closures(root)
    modules, helpers = test_modules(root, closures)
    script_texts = {name: read(os.path.join(root, "plugins", "clerk-dev", "scripts", name + ".py")) for name in closures}
    names = set()
    for path in changed:
        parts = path.split("/")
        stem = os.path.basename(path)[: -len(".py")] if path.endswith(".py") else None
        if path in IGNORED:
            continue
        elif parts[0] == "tests" and len(parts) == 2 and stem and stem.startswith("test_"):
            if os.path.exists(os.path.join(root, path)):
                names.add(stem)
        elif parts[:3] == ["plugins", "clerk-dev", "scripts"] and len(parts) == 4 and stem:
            names |= {module.name for module in modules if module.reaches(stem, helpers)}
        elif path == "README.md" or (parts[0] == "plugins" and path.endswith(".md")):
            names |= {module.name for module in modules if module.reads_plugin_text}
            readers = {name for name, text in script_texts.items() if reads_file(text, path)}
            names |= {module.name for module in modules if any(module.reaches(script, helpers) for script in readers)}
        elif parts[0] in ("scripts", ".githooks") and len(parts) == 2:
            mention = os.path.basename(path) if parts[0] == "scripts" else parts[0]
            names |= {module.name for module in modules if mention in module.text}
        else:
            return FULL
    return sorted(names)


def git_lines(*args):
    done = subprocess.run(["git", "-C", ROOT, *args], capture_output=True, text=True)
    if done.returncode != 0:
        sys.exit(f"git {' '.join(args)} failed: {done.stderr.strip()}")
    return done.stdout.splitlines()


def changed_paths(rev=None):
    rev = rev or git_lines("merge-base", "HEAD", "main")[0]
    return sorted({*git_lines("diff", "--name-only", rev), *git_lines("ls-files", "--others", "--exclude-standard")})


def run_tests(modules):
    arguments = ["discover", "tests"] if modules == FULL else modules
    env = {**os.environ, "PYTHONPATH": os.path.join(ROOT, "tests")}
    return subprocess.run([sys.executable, "-m", "unittest", *arguments, "-q"], cwd=ROOT, env=env).returncode


def main(argv):
    run = "--run" in argv
    revs = [arg for arg in argv if arg != "--run"]
    if len(revs) > 1:
        sys.exit(__doc__.split("\n\n")[1].strip())
    modules = affected(changed_paths(revs[0] if revs else None))
    if not run:
        print(modules if modules == FULL else " ".join(modules))
    elif modules:
        sys.exit(run_tests(modules))
    else:
        print("no affected tests")


if __name__ == "__main__":
    main(sys.argv[1:])
