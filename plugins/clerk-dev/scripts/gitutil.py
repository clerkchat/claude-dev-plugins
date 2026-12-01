"""Git queries about a worktree and its repository."""
import os, subprocess, sys
from typing import NamedTuple

def git_run(wt, *args):
    return subprocess.run(["git", "-C", wt, *args], capture_output=True, text=True)

def git_failure(wt, args, r):
    return f"git {' '.join(args)} failed in {wt}: {'; '.join(r.stderr.strip().splitlines())}"

def git(wt, *args, check=False):
    r = git_run(wt, *args)
    if check and r.returncode != 0: sys.exit(git_failure(wt, args, r))
    return r.stdout.strip() if r.returncode == 0 else ""

def branch_name(wt): return git(wt, "rev-parse", "--abbrev-ref", "HEAD")

def origin_head(wt): return git(wt, "rev-parse", "--abbrev-ref", "origin/HEAD").removeprefix("origin/")

def remote_main(wt):
    return git(wt, "rev-parse", "--abbrev-ref", "origin/HEAD") or next((r for r in ("origin/main", "origin/master") if git(wt, "rev-parse", "--verify", "-q", r)), "")

def common_dir(wt): return git(wt, "rev-parse", "--path-format=absolute", "--git-common-dir")

class Worktree(NamedTuple):
    path: str
    branch: str

def worktrees(wt, check=False):
    out = []
    for block in git(wt, "worktree", "list", "--porcelain", check=check).split("\n\n"):
        fields = dict(line.partition(" ")[::2] for line in block.splitlines())
        if fields.get("worktree"): out.append(Worktree(os.path.realpath(fields["worktree"]), fields.get("branch", "").removeprefix("refs/heads/")))
    return out
