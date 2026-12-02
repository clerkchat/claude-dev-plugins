"""Git queries about a worktree and its repository."""
import os, subprocess, sys
from typing import NamedTuple

def git_run(worktree, *args):
    return subprocess.run(["git", "-C", worktree, *args], capture_output=True, text=True)

def git_failure(worktree, args, result):
    return f"git {' '.join(args)} failed in {worktree}: {'; '.join(result.stderr.strip().splitlines())}"

def git(worktree, *args, check=False):
    result = git_run(worktree, *args)
    if check and result.returncode != 0: sys.exit(git_failure(worktree, args, result))
    return result.stdout.strip() if result.returncode == 0 else ""

def branch_name(worktree): return git(worktree, "rev-parse", "--abbrev-ref", "HEAD")

def origin_head(worktree): return git(worktree, "rev-parse", "--abbrev-ref", "origin/HEAD").removeprefix("origin/")

def remote_main(worktree):
    return git(worktree, "rev-parse", "--abbrev-ref", "origin/HEAD") or next((ref for ref in ("origin/main", "origin/master") if git(worktree, "rev-parse", "--verify", "-q", ref)), "")

def common_dir(worktree): return git(worktree, "rev-parse", "--path-format=absolute", "--git-common-dir")

class Worktree(NamedTuple):
    path: str
    branch: str

def worktrees(worktree, check=False):
    out = []
    for block in git(worktree, "worktree", "list", "--porcelain", check=check).split("\n\n"):
        fields = dict(line.partition(" ")[::2] for line in block.splitlines())
        if fields.get("worktree"): out.append(Worktree(os.path.realpath(fields["worktree"]), fields.get("branch", "").removeprefix("refs/heads/")))
    return out
