#!/usr/bin/env python3
USAGE = """Manage a worktree's deferred list (paths.py deferred).

A deferred item is a known gap with a path chosen for now: marking a finding,
question, follow-up, or pass item Defer adds one, and the source's outcome names
it. The file is a Markdown checkbox list in the items format.

Usage:
  deferred.py add WORKTREE "what" --from SRC --path "what was done for now" --open "what is left" [--revisit "when to look again"] [--instruction "Discuss" [--note "..."]]
  deferred.py list WORKTREE [--open]
  deferred.py close WORKTREE DEFER-5s2p [--ref <sha or reason>] [--status fixed|wont-fix]
  deferred.py reopen WORKTREE DEFER-5s2p
  deferred.py set WORKTREE DEFER-5s2p "Refine" [--note "..."]

An item's id is <repo>:<branch>:DEFER-<number>, and a command takes it as typed:
any case, with or without the dash, and a prefix of the number, at least four
characters long, that names one item. SRC is a finding "F-k3f9", a question "BRIEF-4tn8.CHECK-1.Q-6", a pass item
"PASS-7qm2.4", a handoff "BUILD-9bz3", or "this session"; text that names one id
is stored as that id.

Item format:
  - [ ] api:feat/x:DEFER-5s2pd9y. The retry has no backoff.
    - From: api:feat/x:PASS-7qm2c0d.1
    - Path: retries at once
    - Open: a backoff
    - Created: 2026-12-01T15:20:09.871Z
    - Added: 2026-12-01
    - Status: open
"""
import argparse, datetime
from loading import load_script
from record_files import in_order, next_id
from records import stored_ids
import ids, paths

items = load_script("items.py")

EXTRAS = ("Path", "Open", "Revisit")
REQUIRED = ("Path", "Open")
CLOSING_STATUSES = ("fixed", "wont-fix")
FIELDS = ("From", *EXTRAS, "Created", "Added", "Instruction", "Status", "Outcome")

HEADER = """# Deferred

Known gaps with a path chosen for now. Kept by the plugin; ticking boxes by
hand is fine. Each item says where it came from, what was done for now (Path),
what is left (Open), and when to look again (Revisit). Close one as fixed with a
commit, or wont-fix with a reason.

"""


def read(path):
    deferred_items = in_order(path, items.read(path, list(FIELDS)), lambda item: item["fields"].get("Created"))
    for item in deferred_items:
        fields = item["fields"]
        item["meta"] = [f"{field}: {fields[field]}" for field in FIELDS if fields.get(field)]
    return deferred_items


def write(path, deferred_items):
    items.write(path, deferred_items, HEADER, order=FIELDS)


def add(deferred_items, iid, text, source, instruction_value=None, note=None, **extra):
    fields = {
        "From": source,
        **{k: extra.get(k) or "" for k in EXTRAS},
        "Created": ids.created(),
        "Added": datetime.date.today().isoformat(),
        "Status": "open",
    }
    item = {"done": False, "id": iid, "text": text.rstrip(".") + ".", "fields": {k: v for k, v in fields.items() if v}, "order": []}
    if instruction_value:
        items.set_instruction(item, instruction_value, note)
    deferred_items.append(item)


def main():
    parser = argparse.ArgumentParser(prog="deferred.py", description=USAGE, formatter_class=argparse.RawDescriptionHelpFormatter)
    subparsers = parser.add_subparsers(dest="cmd", required=True)
    add_parser = subparsers.add_parser("add")
    add_parser.add_argument("wt")
    add_parser.add_argument("text")
    add_parser.add_argument("--from", dest="src", required=True)
    for field in EXTRAS:
        add_parser.add_argument(f"--{field.lower()}", dest=field, required=field in REQUIRED)
    add_parser.add_argument("--instruction")
    add_parser.add_argument("--note")
    list_parser = subparsers.add_parser("list")
    list_parser.add_argument("wt")
    list_parser.add_argument("--open", action="store_true")
    close_parser = subparsers.add_parser("close")
    close_parser.add_argument("wt")
    close_parser.add_argument("iid")
    close_parser.add_argument("--ref")
    close_parser.add_argument("--status", choices=CLOSING_STATUSES, default="fixed")
    reopen_parser = subparsers.add_parser("reopen")
    reopen_parser.add_argument("wt")
    reopen_parser.add_argument("iid")
    set_parser = subparsers.add_parser("set")
    set_parser.add_argument("wt")
    set_parser.add_argument("iid")
    set_parser.add_argument("instruction")
    set_parser.add_argument("--note")
    args = parser.parse_args()
    if args.cmd == "add":
        for field in REQUIRED:
            if not getattr(args, field).strip():
                add_parser.error(f"--{field.lower()} must not be blank")
        iid = next_id(args.wt, ids.DEFER)
    paths.ensure(args.wt)
    path = paths.deferred(args.wt)
    deferred_items = read(path)
    if args.cmd == "add":
        add(
            deferred_items, iid, args.text, stored_ids(args.wt, [args.src])[0], args.instruction, args.note, **{field: getattr(args, field) for field in EXTRAS}
        )
        write(path, deferred_items)
        print(f"{iid} added to {path}")
    elif args.cmd == "list":
        for item in deferred_items:
            if args.open and item["done"]:
                continue
            print(f"{'x' if item['done'] else ' '} {item['id']}. {item['text']}  [{'; '.join(item['meta'])}]")
    else:
        item = items.find(deferred_items, args.iid)
        if args.cmd == "set":
            items.set_instruction(item, args.instruction, args.note)
            write(path, deferred_items)
            print(f"{item['id']}: {item['fields']['Instruction']}")
        else:
            if args.cmd == "close":
                items.close(item, args.status, args.ref)
            else:
                items.reopen(item)
            write(path, deferred_items)
            print(f"{item['id']} {'closed (' + args.status + ')' if args.cmd == 'close' else 'reopened'}")


if __name__ == "__main__":
    main()
