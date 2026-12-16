"""The pass log (paths.py passes): its entry format, reading and writing, and the lookups other scripts make on a pass."""

import os, re
from atomic_files import write_atomic
from loading import load_script
from record_files import find_entry, read_ledger
import ids, paths
import run_files as rf

stale_findings_script = load_script("stale-findings.py")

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


def check_label(entry):
    """The review run a checked pass names: the first part of its Check field."""
    return (entry["f"].get("Check") or "").split(";")[0].strip()


def check_findings(worktree, entry):
    """(label, open findings) of a checked pass's review run, or None when it has no label or no merged findings."""
    label = check_label(entry)
    run = paths.run(worktree, label)
    if not label or not os.path.exists(rf.merged_path(run)):
        return None
    return label, stale_findings_script.open_count(run)


def counts(check):
    """{lens: findings} from a Check field, or None when it holds no counts."""
    match = re.search(r";\s*((?:[a-z-]+ \d+(?:, )?)+)\s*(?:;|$)", check or "")
    return {k: int(v) for k, v in re.findall(r"([a-z-]+) (\d+)", match.group(1))} if match else None
