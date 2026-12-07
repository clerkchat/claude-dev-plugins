#!/usr/bin/env python3
"""Keep a worktree's pass log (paths.py passes).

A pass is a bounded stretch of writing with one focus on one piece of work,
ending in commits and a pass review with only the pass's lenses over only the
pass's commits. The log holds each pass's focus, lenses, piece, mode, commit
range, checklist, and check result. It is read strictly: a line it does not
recognize stops the script rather than being dropped on the next write. A
pass's id is <repo>:<branch>:PASS-<number> with a random number, the passes are
ordered by their Created time, and a command takes a pass as typed: any case,
with or without the dash, and a prefix of the number, at least four characters
long, that names one pass.

Usage:
  passes.py start WORKTREE FOCUS --lenses a,b [--mode claude|guide] [--piece BRIEF-4tn8] [--leave-out FILE ...]
  passes.py item WORKTREE PASS-7qm2 "what to do, with path:line"
  passes.py done WORKTREE PASS-7qm2 N [--na "why not applicable"]
  passes.py end WORKTREE PASS-7qm2
  passes.py note WORKTREE PASS-7qm2 "what to do next"      (an open pass only; "" clears it)
  passes.py range WORKTREE PASS-7qm2
  passes.py run WORKTREE PASS-7qm2                          (the newest run whose target.txt covers the pass's range)
  passes.py check WORKTREE PASS-7qm2 --run LABEL --ran a,b (--findings a=2,b=0 | --result empty|error) [--note "..."]
  passes.py abandon WORKTREE PASS-7qm2 [--note "..."]
  passes.py show WORKTREE PASS-7qm2
  passes.py list WORKTREE [--open]
  passes.py stats WORKTREE

Entry format:
  - [ ] api:feat/x:PASS-7qm2c0d. edge-cases on :feat/x:BRIEF-4tn8v2c
    - Mode: claude
    - Lenses: edge-cases, error-handling
    - Piece: :feat/x:BRIEF-4tn8v2c
    - Status: ended
    - Start: 1a2b3c4
    - End: 5d6e7f8
    - Plugin: 9a8b7c6
    - Left out: src/scratch.ts
    - Created: 2026-12-01T15:02:40.310Z
    - Started: 2026-12-01
    - Items:
      - [x] 1. Empty contact list returns early (src/import.ts:40)
      - [-] 2. Unicode names: not applicable, names are opaque here
      - [ ] 3. Provider timeout leaves the import running (src/import.ts:88)
    - Check: pass-p3-1016; ran edge-cases, error-handling; edge-cases 2, error-handling 0
    - Note: log item 3 once the timeout test passes   (the next-step note of an open pass; status shows it)
"""

import argparse, datetime, os, re, sys
from records import PLUGIN_ROOT, find_entry, load_script, next_id, plugin_version, read_ledger, stored_ids, write_atomic
from gitutil import git, git_run, is_ancestor
import ids, paths
import run_files as rf

STATES = ("open", "ended", "checked", "abandoned")
FIELDS = ("Mode", "Lenses", "Piece", "Status", "Start", "End", "Plugin", "Left out", "Created", "Started", "Check", "Note")
HEADER = """# Passes

Each pass is one focus on one piece of work, checked with only its own lenses.
Kept by passes.py; it reads this file strictly, so edit with care.

"""
ENTRY_RE = re.compile(rf"^- \[( |x)\] ({ids.pattern(ids.PASS)})\. (.+)$")
FIELD_RE = re.compile(r"^  - (" + "|".join(FIELDS) + r"): ?(.*)$")
ITEMS_RE = re.compile(r"^  - Items:\s*$")
ITEM_RE = re.compile(r"^    - \[( |x|-)\] (\d+)\. (.+)$")


def new_pass(match):
    return {"id": match.group(2), "title": match.group(3), "f": {}, "items": [], "in_items": False}


def read_line(entry, line):
    """Reads a line of a pass: the Items heading, an item under it, or a field."""
    if ITEMS_RE.match(line):
        entry["in_items"] = True
        return True
    match = ITEM_RE.match(line)
    if match and entry["in_items"]:
        entry["items"].append({"mark": match.group(1), "n": int(match.group(2)), "text": match.group(3)})
        return True
    match = FIELD_RE.match(line)
    if match:
        entry["f"][match.group(1)] = match.group(2).strip()
        entry["in_items"] = False
        return True
    return False


def read(path):
    passes = read_ledger(path, ENTRY_RE, new_pass, read_line, noun="pass")
    for entry in passes:
        del entry["in_items"]
    return passes


def write(path, passes):
    out = [HEADER]
    for entry in passes:
        out.append(f"- [{'x' if entry['f'].get('Status') in ('checked', 'abandoned') else ' '}] {entry['id']}. {entry['title']}\n")
        for field in FIELDS:
            if entry["f"].get(field):
                out.append(f"  - {field}: {entry['f'][field]}\n")
            if field == "Started" and entry["items"]:
                out.append("  - Items:\n")
                out += [f"    - [{item['mark']}] {item['n']}. {item['text']}\n" for item in entry["items"]]
        out.append("\n")
    write_atomic(path, "".join(out).rstrip("\n") + "\n")


def find(passes, pid):
    return find_entry(passes, pid, ids.PASS)


def dirty(worktree, leave_out=()):
    lines = git_run(worktree, "status", "--porcelain", "--untracked-files=no").stdout.splitlines()
    files = [line[3:].split(" -> ")[-1] for line in lines]
    return [file for file in files if file not in leave_out]


def plugin_stamp():
    sha = git(PLUGIN_ROOT, "log", "-1", "--format=%h", "--", "agents")
    version = plugin_version()
    return sha or (f"v{version}" if version else "unknown")


def check_label(entry):
    """The review run a checked pass names: the first part of its Check field."""
    return (entry["f"].get("Check") or "").split(";")[0].strip()


def check_findings(worktree, entry):
    """(label, open findings) of a checked pass's review run, or None when it has no label or no merged findings."""
    label = check_label(entry)
    run = paths.run(worktree, label)
    if not label or not os.path.exists(rf.merged_path(run)):
        return None
    return label, load_script("stale-findings.py").open_count(run)


def reviews_range(run, start, end):
    target = rf.read_target(run)
    return target.target == f"{start}..{end}" or (rf.same_commit(target.base, start) and rf.same_commit(target.head, end))


def range_run(worktree, start, end):
    """The label of the newest finished run (one with report.md) whose target.txt covers start..end, or None."""
    runs = paths.runs_dir(worktree)
    candidates = (os.path.join(runs, name) for name in (os.listdir(runs) if os.path.isdir(runs) else ()))
    found = [candidate_run for candidate_run in candidates if os.path.exists(rf.report_path(candidate_run)) and reviews_range(candidate_run, start, end)]
    return os.path.basename(max(found, key=lambda candidate_run: os.path.getmtime(rf.target_path(candidate_run)))) if found else None


def counts(check):
    """{lens: findings} from a Check field, or None when it holds no counts."""
    match = re.search(r";\s*((?:[a-z-]+ \d+(?:, )?)+)\s*(?:;|$)", check or "")
    return {k: int(v) for k, v in re.findall(r"([a-z-]+) (\d+)", match.group(1))} if match else None


def main():
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="cmd", required=True)
    start_parser = subparsers.add_parser("start")
    start_parser.add_argument("wt")
    start_parser.add_argument("focus")
    start_parser.add_argument("--lenses", required=True)
    start_parser.add_argument("--mode", choices=("claude", "guide"), default="claude")
    start_parser.add_argument("--piece")
    start_parser.add_argument("--leave-out", nargs="*", default=[])
    item_parser = subparsers.add_parser("item")
    item_parser.add_argument("wt")
    item_parser.add_argument("pid")
    item_parser.add_argument("text")
    done_parser = subparsers.add_parser("done")
    done_parser.add_argument("wt")
    done_parser.add_argument("pid")
    done_parser.add_argument("n", type=int)
    done_parser.add_argument("--na")
    end_parser = subparsers.add_parser("end")
    end_parser.add_argument("wt")
    end_parser.add_argument("pid")
    note_parser = subparsers.add_parser("note")
    note_parser.add_argument("wt")
    note_parser.add_argument("pid")
    note_parser.add_argument("text")
    range_parser = subparsers.add_parser("range")
    range_parser.add_argument("wt")
    range_parser.add_argument("pid")
    run_parser = subparsers.add_parser("run")
    run_parser.add_argument("wt")
    run_parser.add_argument("pid")
    show_parser = subparsers.add_parser("show")
    show_parser.add_argument("wt")
    show_parser.add_argument("pid")
    check_parser = subparsers.add_parser("check")
    check_parser.add_argument("wt")
    check_parser.add_argument("pid")
    check_parser.add_argument("--run", required=True)
    check_parser.add_argument("--ran", required=True)
    source_group = check_parser.add_mutually_exclusive_group(required=True)
    source_group.add_argument("--findings")
    source_group.add_argument("--result", choices=("empty", "error"))
    check_parser.add_argument("--note")
    abandon_parser = subparsers.add_parser("abandon")
    abandon_parser.add_argument("wt")
    abandon_parser.add_argument("pid")
    abandon_parser.add_argument("--note")
    list_parser = subparsers.add_parser("list")
    list_parser.add_argument("wt")
    list_parser.add_argument("--open", action="store_true")
    subparsers.add_parser("stats").add_argument("wt")
    args = parser.parse_args()
    pid = next_id(args.wt, ids.PASS) if args.cmd == "start" else None
    paths.ensure(args.wt)
    path = paths.passes(args.wt)
    passes = read(path)
    today = datetime.date.today().isoformat()

    if args.cmd == "start":
        open_ids = [entry["id"] for entry in passes if entry["f"].get("Status") == "open"]
        if open_ids:
            sys.exit(f"{', '.join(open_ids)} still open; end or abandon it first")
        dirty_files = dirty(args.wt, args.leave_out)
        if dirty_files:
            sys.exit(
                "tracked files have uncommitted changes: "
                + ", ".join(dirty_files)
                + "\ncommit them, or name them with --leave-out to keep them out of this pass"
            )
        piece = stored_ids(args.wt, [args.piece])[0] if args.piece else ""
        lenses = ", ".join(lens.strip() for lens in args.lenses.split(",") if lens.strip())
        title = f"{args.focus} on {piece}" if piece else args.focus
        passes.append(
            {
                "id": pid,
                "title": title,
                "items": [],
                "f": {
                    "Mode": args.mode,
                    "Lenses": lenses,
                    "Piece": piece,
                    "Status": "open",
                    "Start": git(args.wt, "rev-parse", "--short", "HEAD", check=True),
                    "Plugin": plugin_stamp(),
                    "Left out": ", ".join(args.leave_out),
                    "Created": ids.created(),
                    "Started": today,
                },
            }
        )
        write(path, passes)
        print(f"{pid} started at {passes[-1]['f']['Start']}")
        return
    entry = find(passes, args.pid) if args.cmd not in ("list", "stats") else {"f": {}, "items": []}
    if args.cmd == "item":
        number = max([item["n"] for item in entry["items"]] or [0]) + 1
        entry["items"].append({"mark": " ", "n": number, "text": args.text.rstrip()})
        write(path, passes)
        print(f"{entry['id']} item {number}")
    elif args.cmd == "done":
        item = next((candidate for candidate in entry["items"] if candidate["n"] == args.n), None)
        if not item:
            sys.exit(f"{entry['id']} has no item {args.n}")
        item["mark"] = "-" if args.na else "x"
        if args.na:
            item["text"] = re.sub(r":? not applicable.*$", "", item["text"]) + f": not applicable, {args.na}"
        write(path, passes)
        print(f"{entry['id']} item {args.n} {'not applicable' if args.na else 'done'}")
    elif args.cmd == "note":
        if entry["f"].get("Status") != "open":
            sys.exit(f"{entry['id']} is {entry['f'].get('Status')}, not open")
        text = " ".join(args.text.split())
        if text:
            entry["f"]["Note"] = text
        else:
            entry["f"].pop("Note", None)
        write(path, passes)
        print(f"{entry['id']} note " + ("set" if text else "cleared"))
    elif args.cmd == "end":
        if entry["f"].get("Status") != "open":
            sys.exit(f"{entry['id']} is {entry['f'].get('Status')}, not open")
        dirty_files = dirty(args.wt, [file.strip() for file in entry["f"].get("Left out", "").split(",") if file.strip()])
        if dirty_files:
            sys.exit("tracked changes are not committed: " + ", ".join(dirty_files))
        left = [item["n"] for item in entry["items"] if item["mark"] == " "]
        entry["f"]["End"] = git(args.wt, "rev-parse", "--short", "HEAD", check=True)
        entry["f"]["Status"] = "ended"
        if entry["f"]["End"] == entry["f"]["Start"]:
            entry["f"]["Note"] = "no commits"
        write(path, passes)
        print(
            f"{entry['id']} ended at {entry['f']['End']}"
            + (" with no commits" if entry["f"]["End"] == entry["f"]["Start"] else "")
            + (f"; items not done: {', '.join(map(str, left))}" if left else "")
        )
    elif args.cmd == "range":
        if entry["f"].get("Status") not in ("ended", "checked"):
            sys.exit(f"{entry['id']} is {entry['f'].get('Status')}; end it first")
        start, end = entry["f"]["Start"], entry["f"]["End"]
        if start == end:
            sys.exit(f"{entry['id']} has no commits; nothing to check")
        for ref in (start, end):
            if not is_ancestor(args.wt, ref):
                sys.exit(f"{ref} of {entry['id']} is not an ancestor of HEAD; the pass was rebased, squashed, or amended. Re-anchor it by hand or abandon it")
        print(f"{start}..{end}")
    elif args.cmd == "run":
        start, end = entry["f"].get("Start"), entry["f"].get("End")
        if not start or not end:
            sys.exit(f"{entry['id']} has no range; end it first")
        label = range_run(args.wt, start, end)
        if not label:
            sys.exit(f"no run reviews {start}..{end} of {entry['id']}")
        print(label)
    elif args.cmd == "check":
        want = [lens.strip() for lens in entry["f"].get("Lenses", "").split(",") if lens.strip()]
        ran = [lens.strip() for lens in args.ran.split(",") if lens.strip()]
        missing = [lens for lens in want if lens not in ran]
        if args.findings:
            finding_counts = dict(pair.split("=") for pair in args.findings.split(","))
            res = ", ".join(f"{lens} {int(finding_counts.get(lens, 0))}" for lens in ran)
        else:
            res = args.result
        entry["f"]["Check"] = f"{args.run}; ran {', '.join(ran)}; {res}" + (f"; did not run: {', '.join(missing)}" if missing else "")
        if args.note:
            entry["f"]["Note"] = args.note
        entry["f"]["Status"] = "checked"
        write(path, passes)
        print(f"{entry['id']} checked: {entry['f']['Check']}")
        if missing:
            sys.exit(1)
    elif args.cmd == "abandon":
        entry["f"]["Status"] = "abandoned"
        if args.note:
            entry["f"]["Note"] = args.note
        write(path, passes)
        print(f"{entry['id']} abandoned")
    elif args.cmd == "show":
        print(open(path, encoding="utf-8").read().split(f"] {entry['id']}. ", 1)[1].split("\n- [", 1)[0].rstrip())
    elif args.cmd == "list":
        for entry in passes:
            status = entry["f"].get("Status", "")
            if args.open and status not in ("open", "ended"):
                continue
            done = sum(1 for item in entry["items"] if item["mark"] != " ")
            range_text = f"{entry['f'].get('Start', '')}..{entry['f'].get('End', '')}" if entry["f"].get("End") else f"from {entry['f'].get('Start', '')}"
            print(
                f"{entry['id']} {entry['title']}  [{status}; {entry['f'].get('Mode', '')}; {range_text}; items {done}/{len(entry['items'])}"
                + (f"; {entry['f']['Check']}" if entry["f"].get("Check") else "")
                + "]"
            )
    elif args.cmd == "stats":
        by_lens = {}
        for entry in passes:
            check_counts = counts(entry["f"].get("Check"))
            if check_counts is None:
                continue
            for lens, count in check_counts.items():
                stats = by_lens.setdefault(lens, {"passes": 0, "findings": 0, "clean": 0, "plugins": set()})
                stats["passes"] += 1
                stats["findings"] += count
                stats["clean"] += count == 0
                stats["plugins"].add(entry["f"].get("Plugin", "?"))
        if not by_lens:
            print("no checked passes yet")
            return
        print("lens\tpasses\tclean\tfindings\tplugin versions")
        for lens, stats in sorted(by_lens.items()):
            print(f"{lens}\t{stats['passes']}\t{stats['clean']}\t{stats['findings']}\t{', '.join(sorted(stats['plugins']))}")


if __name__ == "__main__":
    main()
