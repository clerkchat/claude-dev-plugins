import os
from typing import NamedTuple
from records import hub, this_repo, workspace
from gitutil import worktrees
import build, passes, paths

def workspace_rows(worktree):
    return {name: os.path.realpath(os.path.expanduser(path)) for name, path in workspace(worktree)[1].items()}

def related_worktrees(worktree, rows):
    real = os.path.realpath(worktree)
    return [(name, path) for name, path in rows.items() if path != real and os.path.isdir(path)]

def builders(worktree, rows):
    """(repo, name, path) of the other worktrees building this feature: the
    workspace's rows, and any worktree of this repository whose workspace
    file names this worktree's hub."""
    try: mine = os.path.realpath(hub(worktree))
    except SystemExit: mine = ""
    out = [(name, name, path) for name, path in related_worktrees(worktree, rows)]
    seen = {os.path.realpath(path) for _, _, path in out} | {os.path.realpath(worktree)}
    for path in (candidate.path for candidate in worktrees(worktree)):
        if path in seen or not os.path.isdir(path): continue
        try: theirs = os.path.realpath(hub(path))
        except SystemExit: continue
        if mine and theirs == mine and path != mine:
            repo = this_repo(path, {})
            out.append((repo, f"{repo} ({os.path.basename(path)})", path)); seen.add(path)
    return out

class BuildLog(NamedTuple):
    name: str
    repo: str
    path: str
    entries: list
    err: str | None
    relinked: list
    unlinked: list

def read_build(worktree, name="", repo=""):
    try:
        found = build.log(worktree)
        return BuildLog(name, repo, worktree, found.entries, None, found.relinked, found.unlinked)
    except SystemExit as e: return BuildLog(name, repo, worktree, [], str(e), [], [])

def builder_logs(worktree, rows):
    return [read_build(path, name, repo) for repo, name, path in builders(worktree, rows)]

def read_passes(worktree):
    """The pass log's entries, or None with the reason when it cannot be read."""
    path = paths.passes(worktree)
    if not os.path.exists(path): return [], None
    try: return passes.read(path), None
    except SystemExit as e: return [], str(e)
