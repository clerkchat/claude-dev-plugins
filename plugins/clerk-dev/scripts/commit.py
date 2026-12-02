#!/usr/bin/env python3
"""Commit named files with a Conventional Commits subject and the Assisted-by trailer.

Usage: commit.py WORKTREE FILE... < message

The only way skills commit. Refuses, committing nothing, a subject that is not
`<type>(<area>)!?: <text>` with a type from the table in skills/review/commits.md,
and any file or staged change under .clerk-dev/. Stages exactly the named files
(deletions included), commits only them, and prints the new short sha.
"""
import os, re, subprocess, sys

import records

COMMITS_MD = os.path.join(records.PLUGIN_ROOT, "skills", "review", "commits.md")
TRAILER_LINE = re.compile(r"^[A-Za-z][A-Za-z-]*: \S")

def allowed_types(path=COMMITS_MD):
    with open(path, encoding="utf-8") as f: rows = [line for line in f if line.startswith("|")]
    return [match.group(1) for line in rows[2:] if (match := re.match(r"\|\s*`([a-z]+)`\s*\|", line))]

def subject_error(subject, types):
    if re.fullmatch(rf"(?:{'|'.join(types)})\([^()\s][^()]*\)!?: \S.*", subject): return None
    return f"subject does not match <type>(<area>)!?: <text> with type one of {', '.join(types)}\n  offending subject: {subject}"

def with_trailer(message, version):
    line = "Assisted-by: Matthias' clerk-dev" + (f" {version}" if version else "")
    paras = message.strip().split("\n\n")
    last = [last_line for last_line in paras[-1].split("\n") if not last_line.startswith("Assisted-by:")]
    if len(paras) > 1 and all(TRAILER_LINE.match(last_line) for last_line in last): paras[-1:] = ["\n".join([line, *last])]
    else: paras.append(line)
    return "\n\n".join(paras) + "\n"

def in_clerk_dev(path): return ".clerk-dev" in os.path.normpath(path).split(os.sep)

def git(worktree, *args, stdin=None):
    result = subprocess.run(["git", "-C", worktree, *args], capture_output=True, text=True, input=stdin)
    if result.returncode != 0: sys.exit(f"git {' '.join(args)} failed: {(result.stderr or result.stdout).strip()}")
    return result.stdout.strip()

def main():
    if len(sys.argv) < 3: sys.exit(__doc__)
    worktree, names = os.path.abspath(sys.argv[1]), sys.argv[2:]
    files = [os.path.relpath(os.path.join(worktree, name), worktree) for name in names]
    message = sys.stdin.read()
    if not message.strip(): sys.exit("empty commit message on stdin")
    err = subject_error(message.strip().split("\n")[0], allowed_types())
    if err: sys.exit(err)
    bad = [file for file in files + git(worktree, "diff", "--cached", "--name-only").split("\n") if file and in_clerk_dev(file)]
    if bad: sys.exit(f"refusing to commit under .clerk-dev/: {', '.join(bad)}")
    gone = [file for file in files if not os.path.lexists(os.path.join(worktree, file))]
    if gone: git(worktree, "rm", "-q", "--cached", "--ignore-unmatch", "--", *gone)
    if len(gone) < len(files): git(worktree, "add", "-A", "--", *[file for file in files if file not in gone])
    git(worktree, "commit", "-q", "-F", "-", "--", *files, stdin=with_trailer(message, records.plugin_version()))
    print(git(worktree, "rev-parse", "--short", "HEAD"))

if __name__ == "__main__": main()
