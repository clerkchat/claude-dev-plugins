#!/usr/bin/env python3
"""Watch review runs on disk and print one line when one moves to its next step.

Usage: progress.py (--run RUN_DIR | --worktree NAME=PATH ...) [--since EPOCH]
         [--interval 30] [--heartbeat 120] [--heartbeat-only] [--once]

Meant to run under the Monitor tool while the orchestrator waits on reviewers:
every stdout line is a notification, so it prints only when a run moves to its
next step (planning, reviewing, merging, verifying, done), or, when none has for
--heartbeat seconds, the same line again. Reviewers finishing within the
reviewing step do not print on their own; their count rides along in the next
line. It reads files only and starts nothing.

A line is compact, for the orchestrator to lay out for the user:
"6 min in · api: reviewing 18/21 (3 min) · clerkai: merging (4 min)". The time
in parentheses is how long that run has been in its current step, read from file
times, so it survives a restart of this script; it is left out under a minute.

--run watches one run directory (this session's run). --worktree watches the
run each per-repository session writes in its worktree (feature mode): the
target of <path>'s latest pointer (paths.py latest) once it was created after
--since (default: when this script started). Progress per run is read from
what the run writes: plan.md's instance list against raw/, merged.md, the
verify/ files, and report.md. The "min in" total counts from --since, else
from the run's plan.md, else from when this script started.

--heartbeat-only prints nothing on step changes, for a run whose reviewers
already report their own completion to the orchestrator. --once prints the
current line and exits. The script exits when every watched run has its report.
"""

import argparse, os, time
import paths
import run_files as rf
from run_files import read_instances


def mtime(path):
    return os.path.getmtime(path) if os.path.exists(path) else None


def state(run):
    """(step, detail, when the step started or None)."""
    if not run or not os.path.isdir(run):
        return ("not started", "", None)
    if os.path.exists(os.path.join(run, "report.md")):
        return ("done", "", None)
    vdir = os.path.join(run, "verify")
    checked = len([name for name in os.listdir(vdir) if name.endswith(".md")]) if os.path.isdir(vdir) else 0
    merged = mtime(rf.merged_path(run))
    if checked:
        return ("verifying", f"{checked} checked", merged)
    inst = read_instances(run)
    raws = [modified for modified in (mtime(os.path.join(run, instance.raw)) for instance in inst or []) if modified]
    if merged:
        return ("merging", "", max(raws, default=None))
    if inst is None:
        return ("planning", "", None)
    return ("reviewing", f"{len(raws)}/{len(inst)}", mtime(os.path.join(run, "plan.md")))


def child_run(path, since):
    link = paths.latest(path)
    if not os.path.exists(link):
        return None
    run = os.path.realpath(link)
    return run if os.stat(run).st_mtime >= since or os.lstat(link).st_mtime >= since else None


def minutes(sec):
    return f"{int(sec // 60)} min"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--run")
    parser.add_argument("--worktree", action="append", default=[])
    parser.add_argument("--since", type=float)
    parser.add_argument("--interval", type=float, default=30)
    parser.add_argument("--heartbeat", type=float, default=120)
    parser.add_argument("--heartbeat-only", action="store_true")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    if not args.run and not args.worktree:
        parser.error("give --run or at least one --worktree")
    start = time.time()
    since = args.since or start
    trees = [spec.split("=", 1) for spec in args.worktree]
    if any(len(tree) != 2 for tree in trees):
        parser.error("--worktree takes NAME=PATH")
    began = args.since or (args.run and mtime(os.path.join(args.run, "plan.md"))) or start

    def snapshot():
        if args.run:
            return [("", state(args.run))]
        return [(name, state(child_run(path, since))) for name, path in trees]

    def line(snap, now, total="{} in"):
        parts = [total.format(minutes(now - began) if now - began >= 60 else "under 1 min")]
        for name, (step, detail, started) in snap:
            text = f"{step} {detail}".strip()
            if started and now - started >= 60:
                text += f" ({minutes(now - started)})"
            parts.append(f"{name}: {text}" if name else text)
        return " · ".join(parts)

    last, last_out = None, start
    while True:
        snap = snapshot()
        now = time.time()
        steps = [step_state[0] for _, step_state in snap]
        finished = all(step_name == "done" for step_name in steps)
        if args.once:
            print(line(snap, now))
            return
        if finished:
            if not args.heartbeat_only:
                print(line(snap, now, "all done after {}"), flush=True)
            return
        if last is not None and steps != last:
            last_out = now
            if not args.heartbeat_only:
                print(line(snap, now), flush=True)
        elif now - last_out >= args.heartbeat:
            print(line(snap, now), flush=True)
            last_out = now
        last = steps
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
