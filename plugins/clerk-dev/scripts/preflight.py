#!/usr/bin/env python3
"""What a review needs to know about a worktree before it starts, in one call.

Usage: preflight.py [WORKTREE ...] [--log N]

For each worktree (default: the current directory) prints a Markdown block:
  - the worktree root, branch, HEAD, and git common directory;
  - the repository's setup lines (<common dir>/clerk-dev/setup) and repo context;
  - the remote main, or that it is missing;
  - for a stacked worktree, the branch its Base line names, or why that line
    no longer holds;
  - when the last fetch was (FETCH_HEAD in the common directory);
  - the merge base with the base ref (the base branch of a stacked worktree,
    else the remote main) and the commit count since it;
  - the branch's commit messages (newest N, default 50), `diff --stat`
    against the merge base, and `status --short`;
  - the plugin's files under .clerk-dev/: branch notes and whether they have a
    Purpose; the role their Role line names, or without the line the evidence
    for inferring it (who opened the branch's pull request, asked of gh and
    skipped when gh is missing or signed out; the pull request the plugin
    posted; how many of the branch's commits are by `git config user.email`);
    the review workspace and its rows, open follow-ups, and the
    latest run with whether it is unfinished and still at HEAD.

Never fetches, writes nothing, and always exits 0: a missing piece is
printed as missing rather than failing the call.
"""

import argparse, os, re
from markdown_text import plural
from record_files import workspace_rows
from records import ROLES, purpose_of, read_branch_notes, role_problem, stated_role
from branch_notes import branch_base
from gitutil import branch_or_head, common_dir, git, git_run, last_fetch, remote_main
from loading import load_script
import backlog_ledger, branch_notes, config, gh_api, paths
import run_files as rf

pr_posted = load_script("pr-posted.py")


def git_raw(repo, *args):
    """Like git(), but keeps leading whitespace, which aligns `--stat` and `status --short`."""
    result = git_run(repo, *args)
    return result.stdout.rstrip() if result.returncode == 0 else ""


def fence(text):
    return ["```", text.rstrip() or "(none)", "```"]


def purpose_state(notes):
    purpose = purpose_of(notes)
    if purpose is None:
        return "missing"
    if "Purpose" not in notes.sections:
        return "present, no Purpose section"
    return "present, Purpose filled in" if purpose else "present, Purpose empty"


def pull_request_evidence(worktree):
    try:
        pull_request = gh_api.pr_view(worktree, "number,author")
        viewer = gh_api.viewer_login(worktree)
    except gh_api.GhError:
        return []
    opener = pull_request["author"]["login"]
    return [f"pull request #{pull_request['number']} opened by " + ("you" if opener == viewer else f"{opener}, not you ({viewer})")]


def posted_evidence(worktree):
    posted = pr_posted.read(worktree)
    return [f"the plugin posted pull request #{posted[0]}"] if posted else []


def commit_evidence(worktree, base):
    if not base:
        return ["no merge base with the remote main, so no commits counted"]
    log = git_run(worktree, "log", "--format=%ae", f"{base}..HEAD")
    if log.returncode != 0:
        return ["could not list the commits since the merge base"]
    authors = log.stdout.split()
    if not authors:
        return ["no commits since the merge base"]
    email = git(worktree, "config", "user.email")
    if not email:
        return [f"{plural(len(authors), 'commit')} since the merge base, and no git user.email to match them to"]
    yours = sum(author.lower() == email.lower() for author in authors)
    return [f"{yours} of {plural(len(authors), 'commit')} since the merge base by you ({email})"]


def role_state(worktree, notes, base):
    stated = stated_role(notes)
    if stated and stated.value in ROLES:
        return stated.value
    if stated:
        return role_problem(stated)
    evidence = pull_request_evidence(worktree) + posted_evidence(worktree) + commit_evidence(worktree, base)
    return "unset; evidence: " + ("; ".join(evidence) or "none")


def latest_run(worktree, head):
    run = os.path.realpath(paths.latest(worktree))
    if not os.path.isdir(run):
        return "none"
    name = paths.run_name(worktree, run)
    if not os.path.exists(rf.target_path(run)):
        return f"`{name}`, stopped before scoping finished"
    target = rf.read_target(run)
    what, run_head = target.target or "?", target.head
    unchecked = len(re.findall(r"^\s*- \[ \]", rf.read_text(os.path.join(run, "progress.md")), re.M))
    if os.path.exists(rf.report_path(run)) and not unchecked:
        state = "finished"
    elif unchecked:
        state = f"unfinished ({unchecked} unchecked progress items)"
    else:
        state = "unfinished (no report yet)"
    where = "at current HEAD" if run_head and run_head == head else (f"at `{run_head[:9]}`, HEAD has moved" if run_head else "HEAD unknown")
    return f"`{name}` of {what}, {state}, {where}"


def heading_lines(worktree, head, common):
    return [
        f"## {config.repo_of(worktree).name} ({branch_or_head(worktree)})",
        "",
        f"- Worktree: `{worktree}`",
        f"- HEAD: `{head[:9]}`",
        f"- Common dir: `{common}`",
    ]


def setup_lines(worktree):
    setup = paths.setup_path(worktree)
    lines = rf.read_text(setup).splitlines()
    context = paths.repo_context_path(worktree)
    return [f"- Setup: {'; '.join(lines) if lines else 'none'}", f"- Repo context: `{context}`" if os.path.exists(context) else "- Repo context: none"]


def stacked_lines(worktree):
    found = branch_notes.base(worktree)
    return [f"- Base: {branch_notes.stacked_on_text(found)}"] if found.named else []


def branch_lines(worktree, head, common, main, base):
    out = [f"- Remote main: `{main}`" if main else "- Remote main: missing (no origin/HEAD, origin/main, or origin/master)"]
    out += stacked_lines(worktree)
    fetched = last_fetch(common)
    out.append(f"- Last fetch: {fetched[0]} ({fetched[1]})" if fetched else "- Last fetch: never (no FETCH_HEAD)")
    if base:
        count = git(worktree, "rev-list", "--count", f"{base}..HEAD")
        out.append(f"- Merge base: `{base[:9]}` ({plural(int(count), 'commit')} on the branch)")
    else:
        out.append("- Merge base: unknown")
    notes = read_branch_notes(worktree)
    out.append(f"- Branch notes: {purpose_state(notes)}")
    out.append(f"- Role: {role_state(worktree, notes, base)}")
    rows = workspace_rows(worktree)
    if rows:
        out.append(
            "- Workspace: "
            + ", ".join(f"{name} `{workspace_path}`" + ("" if os.path.isdir(workspace_path) else " (missing)") for name, workspace_path in rows.items())
        )
    else:
        out.append("- Workspace: none")
    out.append(f"- Open follow-ups: {len(backlog_ledger.owed_followups(worktree))}")
    out.append(f"- Latest run: {latest_run(worktree, head)}")
    return out


def git_sections(worktree, base, log_n):
    out = []
    if base:
        out += ["", f"### Commits (newest {log_n})", ""]
        out += fence(git_raw(worktree, "log", f"-{log_n}", "--format=%h %s%n%b", f"{base}..HEAD"))
        out += ["", "### Changed files", ""]
        out += fence(git_raw(worktree, "diff", "--stat=120", f"{base}...HEAD"))
    out += ["", "### Uncommitted", ""]
    out += fence(git_raw(worktree, "status", "--short"))
    return out + [""]


def block(path, log_n):
    worktree = git(path, "rev-parse", "--show-toplevel")
    if not worktree:
        return [f"## {path}", "", "Not a git worktree (or the path does not exist).", ""]
    head = git(worktree, "rev-parse", "HEAD")
    common = common_dir(worktree)
    main = remote_main(worktree)
    base = branch_base(worktree)
    return (
        heading_lines(worktree, head, common) + setup_lines(worktree) + branch_lines(worktree, head, common, main, base) + git_sections(worktree, base, log_n)
    )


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
