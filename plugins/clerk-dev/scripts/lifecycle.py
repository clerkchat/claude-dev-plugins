#!/usr/bin/env python3
"""Where a feature stands across its whole lifecycle, in one line.

Usage: lifecycle.py WORKTREE [--run LABEL]

Prints the feature's name, then one segment per stage the files show signs
of, in the order design, build, passes, review, PR, joined by " · ":

  lifecycle-progress · design ✓ · build 7/9 (milestone 2) · review round 2 · 6 → 2 open

Each segment carries its own count and never a rolled-up number; a stage with
nothing open shows ✓ after its name. Build and passes are summed over every
worktree building the feature; review and the pull request are read from the
hub worktree, --run naming the hub's review run in place of latest (a
worktree that is not the hub reads the hub's latest). Open design
questions ride after the last segment once a later stage has begun. A build,
pass, review, or approvals check that cannot be read shows as
"build ?", "passes ?", "review ?", or "PR ?"; so do build and passes when
the other worktrees building the feature cannot be named, as when the
repository has no row in the clerk-dev config.

Prints nothing when the worktree has no hub with a started feature. It reads
files and git only, starts nothing, writes nothing, and exits 0.
"""

import argparse, os
from record_files import DESIGN_CHECK, feature_name, hub, records, started, workspace_rows
from loading import load_script
from markdown_text import plural
from records import checks, open_checks
from gitutil import git
from ledgers import builder_logs, read_build, read_passes
import build as build_script, ids, passes as passes_script, paths
import run_files as rf

stale_findings_script = load_script("stale-findings.py")
pr_posted = load_script("pr-posted.py")

SEP = " · "


def segment(name, done, words="", after=""):
    head = " ".join(part for part in (name, "✓" if done else "", words) if part)
    return SEP.join(part for part in (head, after) if part)


def questions_open(asked, settle, word):
    return f"{plural(asked, word)} open" + (f" ({settle} settle-first)" if settle else "")


def design_questions(hub_dir):
    """(open, settle-first) questions across the hub's design checks."""
    found = list(open_checks(hub_dir, lambda check: check["kind"] == DESIGN_CHECK))
    return sum(len(questions) for _, questions, _ in found), sum(len(first) for _, _, first in found)


def has_design(hub_dir):
    return bool(records(hub_dir)) or any(check["kind"] == DESIGN_CHECK for check in checks(hub_dir))


def feature_logs(worktree, hub_dir):
    """The build logs of every worktree building the feature, or None when they cannot all be named."""
    try:
        theirs = builder_logs(worktree, workspace_rows(worktree))
    except SystemExit:
        return None
    logs = [read_build(worktree)] + theirs
    return logs if any(same_path(log.path, hub_dir) for log in logs) else logs + [read_build(hub_dir)]


def same_path(left, right):
    return os.path.realpath(left) == os.path.realpath(right)


def milestone_name(milestone):
    step = ids.step_number(milestone["f"].get("Plan"))
    return str(step) if step is not None else milestone["title"]


def under_way(log):
    """The milestones not yet through; all of them when the pass log cannot be read, which "passes ?" reports."""
    _, passes_err = read_passes(log.path)
    return [
        milestone
        for milestone in build_script.milestones(log.entries)
        if milestone["f"].get("Status") != "abandoned" and (passes_err or not build_script.milestone_view(log.path, milestone).ready)
    ]


def build_segment(logs):
    if not any(log.err or build_script.handoffs(log.entries) or build_script.milestones(log.entries) for log in logs):
        return None
    if any(log.err for log in logs):
        return "build ?"
    try:
        rows = [
            row for log in logs if log.entries for row in build_script.progress(log.path, log.entries) if row.record and row.record.get("status") == "active"
        ]
        current = [milestone for log in logs for milestone in under_way(log)]
    except SystemExit:
        return "build ?"
    entries = [entry for log in logs for entry in build_script.handoffs(log.entries)]
    done, counted = build_script.totals(rows)
    stopped = sum(1 for entry in entries if entry["f"].get("Status") == "stopped")
    busy = any(entry["f"].get("Status") in build_script.OPEN for entry in entries)
    words = " ".join(part for part in (f"{done}/{counted}" if counted else "", f"(milestone {milestone_name(current[-1])})" if current else "") if part)
    return segment("build", done == counted and not current and not busy, words, f"{plural(stopped, 'handoff')} stopped" if stopped else "")


def changed_nothing(entry):
    return entry["f"].get("Status") == "ended" and entry["f"].get("Note") == "no commits"


def outside_milestones(passes, entries):
    briefs = {milestone["f"]["Brief"] for milestone in build_script.milestones(entries) if milestone["f"].get("Brief")}
    return [entry for entry in passes if entry["f"].get("Status") != "abandoned" and not changed_nothing(entry) and entry["f"].get("Piece") not in briefs]


def passes_segment(logs):
    counted, unreadable = [], False
    for log in logs:
        pass_entries, err = read_passes(log.path)
        unreadable |= bool(err)
        counted += [(log.path, entry) for entry in outside_milestones(pass_entries, log.entries)]
    if unreadable:
        return "passes ?"
    if not counted:
        return None
    checked = [(worktree, entry) for worktree, entry in counted if entry["f"].get("Status") == "checked"]
    left = sum((passes_script.check_findings(worktree, entry) or ("", 0))[1] for worktree, entry in checked)
    return segment("passes", len(checked) == len(counted) and not left, f"{len(checked)}/{len(counted)} checked", f"{left} open" if left else "")


def log_segments(logs):
    if logs is None:
        return "build ?", "passes ?"
    return build_segment(logs), passes_segment(logs)


def review_segment(run):
    if not run:
        return None
    try:
        return review_text(run)
    except (OSError, ValueError):
        return "review ?"


def review_text(run):
    chain = rf.run_chain(run)
    latest, triage = stale_findings_script.open_count(run), len(stale_findings_script.unmarked(run))
    left = f"{latest} open" + (f" ({triage} to triage)" if triage else "")
    if len(chain) == 1:
        return segment("review", not latest, "", left if latest else "")
    before = stale_findings_script.open_count(chain[1])
    stalled = ", not converging" if latest and latest >= before else ""
    return segment("review", not latest, f"round {len(chain)}", f"{before} → {left}{stalled}")


def pr_segment(hub_dir, run):
    drafted = os.path.exists(paths.pr_description(hub_dir))
    posted = pr_posted.read(hub_dir) is not None
    try:
        approved = bool(run and rf.read_approvals(run))
    except (OSError, ValueError):
        return "PR ?"
    states = (("approved", approved), ("posted", posted), ("drafted", drafted))
    return next((f"PR {word}" for word, active in states if active), None)


def strip(worktree, run=None):
    """The feature's lifecycle strip, or "" when wt has no hub with a started feature."""
    try:
        hub_dir = hub(worktree)
    except SystemExit:
        return ""
    if not started(hub_dir):
        return ""
    logs = feature_logs(worktree, hub_dir)
    review = rf.review_run(hub_dir, run if same_path(worktree, hub_dir) else None)
    later = [segment_text for segment_text in (*log_segments(logs), review_segment(review), pr_segment(hub_dir, review)) if segment_text]
    asked, settle = design_questions(hub_dir)
    design = []
    if has_design(hub_dir):
        design = [segment("design", not asked, "", "" if later or not asked else questions_open(asked, settle, "question"))]
    if later and asked:
        later[-1] += SEP + questions_open(asked, settle, "design question")
    return SEP.join([feature_name(hub_dir) or "feature", *design, *later])


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("worktree")
    parser.add_argument("--run")
    args = parser.parse_args()
    worktree = git(args.worktree, "rev-parse", "--show-toplevel") or os.path.realpath(args.worktree)
    line = strip(worktree, args.run)
    if line:
        print(line)


if __name__ == "__main__":
    main()
