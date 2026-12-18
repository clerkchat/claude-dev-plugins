"""Git queries about a worktree and its repository."""

import datetime, os, subprocess, sys, time
from typing import NamedTuple


REMEMBERED_READS = (
    ("rev-parse",),
    ("merge-base",),
    ("log",),
    ("worktree", "list"),
    ("rev-list",),
    ("show",),
    ("for-each-ref",),
    ("ls-files",),
    ("remote", "get-url"),
)
# These read files the scripts write directly, without a git command that would forget, so they run every time.
WORKING_TREE_READS = (("status",), ("diff",), ("check-ignore",))

# Git exits 1 for a deterministic "no" (a missing ref, a detached HEAD, not an ancestor); a higher code is an error that may pass.
REMEMBERED_EXIT_CODES = (0, 1)

# A script that changes git state other than through git_run must call forget(), or it reads stale answers.
answers = {}


def forget():
    answers.clear()


def is_symbolic_ref_read(args):
    if args[:1] != ("symbolic-ref",):
        return False
    refs = [arg for arg in args[1:] if not arg.startswith("-")]
    return len(refs) == 1 and not {"-d", "--delete"} & set(args)


def is_one_of(args, commands):
    return any(args[: len(command)] == command for command in commands)


def is_remembered_read(args):
    return is_symbolic_ref_read(args) or is_one_of(args, REMEMBERED_READS)


def spawn_git(worktree, args, input=None):
    return subprocess.run(["git", "-C", worktree, *args], capture_output=True, text=True, input=input)


def git_run(worktree, *args, input=None):
    if is_one_of(args, WORKING_TREE_READS):
        return spawn_git(worktree, args, input)
    if not is_remembered_read(args):
        forget()
        return spawn_git(worktree, args, input)
    if input is not None:
        return spawn_git(worktree, args, input)
    key = (os.path.realpath(worktree), args)
    if key in answers:
        return answers[key]
    result = spawn_git(worktree, args)
    if result.returncode in REMEMBERED_EXIT_CODES:
        answers[key] = result
    return result


def git_failure(worktree, args, result):
    return f"git {' '.join(args)} failed in {worktree}: {'; '.join((result.stderr or result.stdout).strip().splitlines())}"


def git(worktree, *args, check=False, input=None):
    result = git_run(worktree, *args, input=input)
    if check and result.returncode != 0:
        sys.exit(git_failure(worktree, args, result))
    return result.stdout.strip() if result.returncode == 0 else ""


def branch_or_head(worktree):
    return git(worktree, "rev-parse", "--abbrev-ref", "HEAD")


def branch_of(worktree):
    return git(worktree, "symbolic-ref", "--short", "-q", "HEAD")


def origin_head(worktree):
    return git(worktree, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD").removeprefix("origin/")


def remote_main(worktree):
    return (
        f"origin/{head}"
        if (head := origin_head(worktree))
        else next((ref for ref in ("origin/main", "origin/master") if git(worktree, "rev-parse", "--verify", "-q", ref)), "")
    )


def has_ref(worktree, ref):
    return bool(git(worktree, "rev-parse", "--verify", "-q", ref))


def bare_branch(name):
    """The branch a name given as origin/<branch> or <branch> refers to; exits when it names no branch."""
    branch = name.removeprefix("origin/")
    if branch in ("", "HEAD"):
        sys.exit(f"{name} names no branch; give the branch by its name")
    return branch


def branch_ref(worktree, branch):
    """The local branch, else its origin ref, else "": the ref that names where the branch is."""
    if has_ref(worktree, f"refs/heads/{branch}"):
        return branch
    return f"origin/{branch}" if has_ref(worktree, f"refs/remotes/origin/{branch}") else ""


def is_ancestor(worktree, ancestor, descendant="HEAD"):
    return git_run(worktree, "merge-base", "--is-ancestor", ancestor, descendant).returncode == 0


def merge_base(worktree, left, right):
    return git(worktree, "merge-base", left, right)


def merge_base_or_exit(worktree, left, right):
    """The merge base of left and right, "" when they share none or left names no commit yet (an unborn HEAD); exits with git's message when git fails otherwise."""
    args = ("merge-base", left, right)
    result = git_run(worktree, *args)
    if result.returncode > 1:
        if not has_ref(worktree, left):
            return ""
        sys.exit(git_failure(worktree, args, result))
    return result.stdout.strip()


def common_dir(worktree):
    return git(worktree, "rev-parse", "--path-format=absolute", "--git-common-dir")


def age(seconds):
    if seconds < 3600:
        return f"{int(seconds // 60)} minutes ago"
    if seconds < 2 * 86400:
        return f"{int(seconds // 3600)} hours ago"
    return f"{int(seconds // 86400)} days ago"


def last_fetch(common):
    fetch_head = os.path.join(common, "FETCH_HEAD")
    if not os.path.exists(fetch_head):
        return None
    mtime = os.path.getmtime(fetch_head)
    return datetime.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M"), age(time.time() - mtime)


class Worktree(NamedTuple):
    path: str
    branch: str


def worktrees(worktree, check=False):
    out = []
    for block in git(worktree, "worktree", "list", "--porcelain", check=check).split("\n\n"):
        fields = dict(line.partition(" ")[::2] for line in block.splitlines())
        if fields.get("worktree"):
            out.append(Worktree(os.path.realpath(fields["worktree"]), fields.get("branch", "").removeprefix("refs/heads/")))
    return out


def checked_out_at(worktree, branch):
    return next((found.path for found in worktrees(worktree) if found.branch == branch), None)
