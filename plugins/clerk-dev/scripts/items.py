#!/usr/bin/env python3
"""Read and write item files: deferred items (api:feat/x:DEFER-5s2pd9y) and the questions of a check or survey (Q-3).

An item file is a Markdown checkbox list, one item per top-level checkbox with
its fields as a nested bullet list, so a Markdown formatter keeps the layout.
Every item has an Instruction (what to do) and a Status (where it stands), in
the vocabulary of `skills/review/tracking.md` "Items"; the box is ticked
exactly when the status is fixed, wont-fix, or deferred. A box ticked by hand
with no status reads as fixed.

Usage:
  items.py list FILE [--open]
  items.py set FILE ID "Fix as noted" [--note "..."]
  items.py status FILE ID STATUS [--ref "commit, record, or reason"]
  items.py validate FILE

ID is a question typed as Q-3, q3, or 3, or a deferred item typed as its id or
a prefix of its number, at least four characters long, that names one item
(DEFER-5s2p, 5s2p).

Other scripts import read(), write(), and the constants.
"""

import argparse, datetime, os, re, sys
from markdown_text import parse
from records import QUESTION, SURVEY, check_header, entry_with_id, find_entry, question_id, question_number, write_atomic
import ids

INSTRUCTIONS = ("Fix as recommended", "Fix as noted", "Discuss", "Defer", "Ignore", "Refine")
STATUSES = ("open", "in-progress", "fixed", "wont-fix", "deferred")
DONE = ("fixed", "wont-fix", "deferred")
DESIGN_WEIGHTS = ("settle-first", "worth-settling", "note")
SURVEY_WEIGHTS = ("do-first", "worth-doing", "note")
SURVEY_KINDS = ("refactor", "trap")
ABSOLUTE_WHERE = re.compile(r"^/\S*:\d+$")


def not_done(items):
    return [item for item in items if not item["done"]]


ITEM_ID = rf"(?:{ids.pattern()}|{QUESTION})"
CHECKBOX = r"[-*+] \[([ xX])\] "
CHECKBOX_RE = re.compile(f"^{CHECKBOX}")
ITEM_RE = re.compile(rf"^{CHECKBOX}({ITEM_ID})\.(?:\s+(.*))?$")


def labels_in(path):
    """Field labels used in a file: every `  - Label:` under an item."""
    if not os.path.exists(path):
        return []
    seen = []
    for line in open(path, encoding="utf-8"):
        match = re.match(r"^\s+[-*+]\s+([A-Z][A-Za-z ]{1,24}):\s", line)
        if match and match.group(1) not in seen:
            seen.append(match.group(1))
    return seen


def read(path, labels=None):
    """Items as {id, done, text, fields, order}. Everything indented under an
    item's checkbox belongs to it; bullet markers are dropped, the text is read
    as one paragraph, and it is split on the field labels, so a file a formatter
    rewrapped or re-indented reads the same. `labels` defaults to those the file
    uses plus Instruction, Status, and Outcome."""
    if not os.path.exists(path):
        return []
    labels = list(labels or labels_in(path))
    for label in ("Instruction", "Status", "Outcome"):
        if label not in labels:
            labels.append(label)
    split = re.compile(r"(?:^|\s)(" + "|".join(re.escape(label) for label in sorted(labels, key=len, reverse=True)) + r"):(?=\s|$)")
    items, cur = [], None
    for number, raw in enumerate(open(path, encoding="utf-8"), 1):
        line = raw.rstrip("\n")
        match = ITEM_RE.match(line)
        if match:
            cur = {"done": match.group(1).lower() == "x", "id": match.group(2), "lines": [match.group(3) or ""]}
            items.append(cur)
            continue
        if CHECKBOX_RE.match(line):
            sys.exit(f"{path}:{number}: {line!r} has no item id of the form <repo>:<branch>:DEFER-<number> or Q-<number>; fix it by hand, nothing was written")
        if not line.strip():
            continue
        if cur and line[0] in " \t":
            cur["lines"].append(re.sub(r"^[-*+]\s+", "", line.strip()))
        else:
            cur = None
    for item in items:
        parts = split.split(" ".join(item.pop("lines")))
        item["text"] = parts[0].strip()
        item["fields"] = {k: v.strip() for k, v in zip(parts[1::2], parts[2::2])}
        item["order"] = [label for label in parts[1::2]]
        status = item["fields"].get("Status", "").lower()
        if not status:
            item["fields"]["Status"] = "fixed" if item["done"] else "open"
        item["done"] = item["fields"]["Status"] in DONE
    return items


def write(path, items, header, order=()):
    """Write items under `header`, fields in `order` first, then as read."""
    out = [header]
    for item in items:
        item["done"] = item["fields"].get("Status", "open") in DONE
        out.append(f"- [{'x' if item['done'] else ' '}] {item['id']}. {item['text']}\n")
        keys = [label for label in order if label in item["fields"]] + [
            label for label in item.get("order", []) if label not in order and label in item["fields"]
        ]
        keys += [label for label in item["fields"] if label not in keys]
        for label in keys:
            out.append(f"  - {label}:{' ' + item['fields'][label] if item['fields'][label] else ''}\n")
        out.append("\n")
    write_atomic(path, "".join(out).rstrip("\n") + "\n")


def header_of(path):
    """Everything before the first item, kept as it is on rewrite."""
    text = open(path, encoding="utf-8").read()
    match = re.search(rf"^{CHECKBOX}{ITEM_ID}\.", text, re.M)
    return text[: match.start()] if match else text.rstrip("\n") + "\n\n"


def instruction(value):
    matched = next((name for name in INSTRUCTIONS if name.lower() == value.strip().lower()), None)
    if not matched:
        sys.exit(f"unknown instruction {value!r}; one of: {', '.join(INSTRUCTIONS)}")
    return matched


def base(value):
    """The instruction without its note: "Fix as noted: shorter wording" -> "Fix as noted"."""
    return value.split(":", 1)[0].strip()


def set_status(item, status, ref=None):
    if status not in STATUSES:
        sys.exit(f"unknown status {status!r}; one of: {', '.join(STATUSES)}")
    item["fields"]["Status"] = status
    if ref:
        item["fields"]["Outcome"] = f"{datetime.date.today().isoformat()} {ref}"
    elif status == "open":
        item["fields"].pop("Outcome", None)


def is_question(item):
    return bool(re.fullmatch(QUESTION, item["id"]))


def find(items, text):
    """The item typed text names: a question by its number when the items are
    questions, else a deferred item by its id."""
    if not any(map(is_question, items)):
        return find_entry(items, text, ids.DEFER)
    number = question_number(text)
    item = entry_with_id(items, question_id(number)) if number is not None else None
    if not item:
        sys.exit(f"{text} not found")
    return item


def first_token(value):
    return (value.split() or [""])[0]


def check_problems(path, items):
    kind, _ = check_header(open(path, encoding="utf-8").read(), parse(path)[0].get("id", ""))
    survey = kind == SURVEY
    weights = SURVEY_WEIGHTS if survey else DESIGN_WEIGHTS
    bad = []
    for item in items:
        fields = item["fields"]
        if fields.get("Weight") and first_token(fields["Weight"]) not in weights:
            bad.append(f"{item['id']}: weight {fields['Weight']!r}")
        if survey and fields.get("Kind") and fields["Kind"].strip() not in SURVEY_KINDS:
            bad.append(f"{item['id']}: kind {fields['Kind']!r}")
        if survey and fields.get("Where") and not ABSOLUTE_WHERE.match(fields["Where"].strip()):
            bad.append(f"{item['id']}: where {fields['Where']!r}")
    return bad


def close(item, status, ref=None):
    set_status(item, status, (f"in {ref}" if re.fullmatch(r"[0-9a-f]{7,40}", ref) else ref) if ref else "closed")


def reopen(item):
    set_status(item, "open")


def set_instruction(item, value, note=None):
    item["fields"]["Instruction"] = instruction(value) + (f": {note}" if note else "")


def main():
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="cmd", required=True)
    list_parser = subparsers.add_parser("list")
    list_parser.add_argument("file")
    list_parser.add_argument("--open", action="store_true")
    set_parser = subparsers.add_parser("set")
    set_parser.add_argument("file")
    set_parser.add_argument("iid")
    set_parser.add_argument("value")
    set_parser.add_argument("--note")
    status_parser = subparsers.add_parser("status")
    status_parser.add_argument("file")
    status_parser.add_argument("iid")
    status_parser.add_argument("value")
    status_parser.add_argument("--ref")
    subparsers.add_parser("validate").add_argument("file")
    args = parser.parse_args()
    if not os.path.exists(args.file):
        sys.exit(f"{args.file} does not exist")
    items = read(args.file)
    if args.cmd == "list":
        for item in items:
            if args.open and item["done"]:
                continue
            fields = item["fields"]
            print(
                f"{'x' if item['done'] else ' '} {item['id']}. {item['text']}  [{fields.get('Instruction') or 'no instruction'}; {fields['Status']}"
                + (f"; {fields['Outcome']}" if fields.get("Outcome") else "")
                + "]"
            )
    elif args.cmd == "validate":
        bad = [
            f"{item['id']}: instruction {item['fields']['Instruction']!r}"
            for item in items
            if item["fields"].get("Instruction") and base(item["fields"]["Instruction"]) not in INSTRUCTIONS
        ]
        bad += [f"{item['id']}: status {item['fields']['Status']!r}" for item in items if item["fields"]["Status"] not in STATUSES]
        bad += check_problems(args.file, items)
        print("\n".join(bad) or f"{len(items)} items, all valid")
        sys.exit(1 if bad else 0)
    else:
        item = find(items, args.iid)
        if args.cmd == "set":
            set_instruction(item, args.value, args.note)
        else:
            set_status(item, args.value, args.ref)
        write(args.file, items, header_of(args.file), order=labels_in(args.file))
        print(f"{item['id']}: {item['fields'].get('Instruction') or 'no instruction'}; {item['fields']['Status']}")


if __name__ == "__main__":
    main()
