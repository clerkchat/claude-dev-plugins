#!/usr/bin/env python3
"""What a review needs to know about a worktree before it starts, in one call.

Usage: preflight.py [WORKTREE ...] [--log N]

For each worktree (default: the current directory) prints a Markdown block:
  - the worktree root, branch, HEAD, and git common directory;
  - the repository's setup lines (<common dir>/clerk-dev/setup) and repo context;
  - the remote main, or that it is missing;
  - when the last fetch was (FETCH_HEAD in the common directory);
  - the merge base with the remote main and the commit count since it;
  - the branch's commit messages (newest N, default 50), `diff --stat`
    against the merge base, and `status --short`;
  - the plugin's files under .clerk-dev/: branch notes and whether they have a
    Purpose, the review workspace and its rows, open follow-ups, and the
    latest run with whether it is unfinished and still at HEAD.

Never fetches, writes nothing, and always exits 0: a missing piece is
printed as missing rather than failing the call.
"""
import argparse, os, re, subprocess
from records import load_script, plural
from gitutil import branch_name, common_dir, git, remote_main
from ledgers import workspace_rows
import paths
import run_files as rf

def git_raw(repo, *args):
    """Like git(), but keeps leading whitespace, which aligns `--stat` and `status --short`."""
    result = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)
    return result.stdout.rstrip() if result.returncode == 0 else ""

def fence(text):
    return ["```", text.rstrip() or "(none)", "```"]

def purpose_state(path):
    if not os.path.exists(path): return "missing"
    text = open(path, encoding="utf-8").read()
    rec = load_script("records.py")
    if not rec.has_section(text, "Purpose"): return "present, no Purpose section"
    return "present, Purpose filled in" if rec.body_section(text, "Purpose") else "present, Purpose empty"

def latest_run(worktree, head):
    run = os.path.realpath(paths.latest(worktree))
    if not os.path.isdir(run): return "none"
    name = paths.run_name(worktree, run)
    if not os.path.exists(rf.target_path(run)): return f"`{name}`, stopped before scoping finished"
    target = rf.read_target(run)
    what, run_head = target.target or "?", target.head
    progress = os.path.join(run, "progress.md")
    unchecked = len(re.findall(r"^\s*- \[ \]", open(progress, encoding="utf-8").read(), re.M)) if os.path.exists(progress) else 0
    if os.path.exists(os.path.join(run, "report.md")) and not unchecked: state = "finished"
    elif unchecked: state = f"unfinished ({unchecked} unchecked progress items)"
    else: state = "unfinished (no report yet)"
    where = "at current HEAD" if run_head and run_head == head else (f"at `{run_head[:9]}`, HEAD has moved" if run_head else "HEAD unknown")
    return f"`{name}` of {what}, {state}, {where}"

def block(path, log_n):
    out = []
    worktree = git(path, "rev-parse", "--show-toplevel")
    if not worktree:
        return [f"## {path}", "", "Not a git worktree (or the path does not exist).", ""]
    rows = workspace_rows(worktree)
    branch = branch_name(worktree)
    head = git(worktree, "rev-parse", "HEAD")
    rec = load_script("records.py")
    common = common_dir(worktree)
    out += [f"## {rec.this_repo(worktree, rows)} ({branch})", "",
            f"- Worktree: `{worktree}`", f"- HEAD: `{head[:9]}`", f"- Common dir: `{common}`"]

    setup = rec.setup_path(worktree)
    lines = open(setup, encoding="utf-8").read().strip().splitlines() if os.path.exists(setup) else []
    out.append(f"- Setup: {'; '.join(lines) if lines else 'none'}")
    context = rec.repo_context_path(worktree)
    out.append(f"- Repo context: `{context}`" if os.path.exists(context) else "- Repo context: none")

    main = remote_main(worktree)
    out.append(f"- Remote main: `{main}`" if main else "- Remote main: missing (no origin/HEAD, origin/main, or origin/master)")
    fetched = rec.last_fetch(common)
    out.append(f"- Last fetch: {fetched[0]} ({fetched[1]})" if fetched else "- Last fetch: never (no FETCH_HEAD)")

    base = git(worktree, "merge-base", "HEAD", main) if main else ""
    if base:
        count = git(worktree, "rev-list", "--count", f"{base}..HEAD")
        out.append(f"- Merge base: `{base[:9]}` ({plural(int(count), 'commit')} on the branch)")
    else:
        out.append("- Merge base: unknown")

    out.append(f"- Branch notes: {purpose_state(paths.notes(worktree))}")
    if rows:
        out.append("- Workspace: " + ", ".join(f"{name} `{workspace_path}`" + ("" if os.path.isdir(workspace_path) else " (missing)") for name, workspace_path in rows.items()))
    else:
        out.append("- Workspace: none")
    out.append(f"- Open follow-ups: {len(load_script("backlog.py").owed_followups(worktree))}")
    out.append(f"- Latest run: {latest_run(worktree, head)}")

    if base:
        out += ["", f"### Commits (newest {log_n})", ""]
        out += fence(git_raw(worktree, "log", f"-{log_n}", "--format=%h %s%n%b", f"{base}..HEAD"))
        out += ["", "### Changed files", ""]
        out += fence(git_raw(worktree, "diff", "--stat=120", f"{base}...HEAD"))
    out += ["", "### Uncommitted", ""]
    out += fence(git_raw(worktree, "status", "--short"))
    out.append("")
    return out

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("worktrees", nargs="*", default=["."])
    parser.add_argument("--log", type=int, default=50)
    args = parser.parse_args()
    out = []
    for path in args.worktrees:
        try:
            out += block(os.path.expanduser(path), args.log)
        except (Exception, SystemExit) as e:  # report and go on; one bad worktree should not hide the others
            out += [f"## {path}", "", f"preflight failed: {e}", ""]
    print("\n".join(out))

if __name__ == "__main__":
    main()
