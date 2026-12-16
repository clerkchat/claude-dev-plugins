import os
from typing import NamedTuple
from record_files import hub
from gitutil import worktrees
import build, config, pass_ledger, paths


def related_worktrees(worktree, rows):
    real = os.path.realpath(worktree)
    return [(name, path) for name, path in rows.items() if path != real and os.path.isdir(path)]


def hub_or_none(worktree):
    try:
        return os.path.realpath(hub(worktree))
    except SystemExit:
        return None


def builders(worktree, rows):
    """(repo, name, path) of the other worktrees building this feature: the
    workspace's rows, and any worktree of this repository whose workspace
    file names this worktree's hub."""
    mine = hub_or_none(worktree)
    out = [(name, name, path) for name, path in related_worktrees(worktree, rows)]
    seen = {os.path.realpath(path) for _, _, path in out} | {os.path.realpath(worktree), mine}
    sharing = [
        path
        for path in dict.fromkeys(candidate.path for candidate in worktrees(worktree))
        if path not in seen and os.path.isdir(path) and mine and hub_or_none(path) == mine
    ]
    if not sharing:
        return out
    repo = config.repo_of(worktree).name
    return out + [(repo, f"{repo} ({os.path.basename(path)})", path) for path in sharing]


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
    except SystemExit as e:
        return BuildLog(name, repo, worktree, [], str(e), [], [])


def builder_logs(worktree, rows):
    return [read_build(path, name, repo) for repo, name, path in builders(worktree, rows)]


def read_passes(worktree):
    """The pass log's entries, or None with the reason when it cannot be read."""
    path = paths.passes(worktree)
    if not os.path.exists(path):
        return [], None
    try:
        return pass_ledger.read(path), None
    except SystemExit as e:
        return [], str(e)
