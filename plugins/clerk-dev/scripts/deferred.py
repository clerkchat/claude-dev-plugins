#!/usr/bin/env python3
USAGE = """Manage a worktree's deferred list (paths.py deferred).

A deferred item is a known gap with a path chosen for now: marking a finding,
question, follow-up, or pass item Defer adds one, and the source's outcome names
it. The file is a Markdown checkbox list in the items format.

Usage:
  deferred.py add WORKTREE "what" --from SRC --path "what was done for now" --open "what is left" [--revisit "when to look again"]
  deferred.py list WORKTREE [--open]
  deferred.py close WORKTREE DEFER-3 [--ref <sha or reason>] [--status fixed|wont-fix]
  deferred.py reopen WORKTREE DEFER-3
  deferred.py set WORKTREE DEFER-3 "Refine" [--note "..."]

SRC is a finding "<run> N", a question "BRIEF-18-1.Q-6", a pass item "PASS-3.4",
a handoff "BUILD-9", or "this session".
"""
import argparse, datetime, os
from records import load_script
import old_ids as ids
import paths

items = load_script("items.py")

EXTRAS = ("Path", "Open", "Revisit")
REQUIRED = ("Path", "Open")
CLOSING_STATUSES = ("fixed", "wont-fix")
FIELDS = ("From", *EXTRAS, "Added", "Instruction", "Status", "Outcome")

HEADER = """# Deferred

Known gaps with a path chosen for now. Kept by the plugin; ticking boxes by
hand is fine. Each item says where it came from, what was done for now (Path),
what is left (Open), and when to look again (Revisit). Close one as fixed with a
commit, or wont-fix with a reason.

"""

def read(path):
    deferred_items = items.read(path, list(FIELDS))
    for item in deferred_items:
        fields = item["fields"]
        item["meta"] = [f"{field}: {fields[field]}" for field in FIELDS if fields.get(field)]
    return deferred_items

def write(path, deferred_items): items.write(path, deferred_items, HEADER, order=FIELDS)

def add(deferred_items, text, source, instruction_value=None, **extra):
    iid = ids.item(ids.DEFERRED, ids.next_number([item["id"] for item in deferred_items], ids.DEFERRED))
    fields = {"From": source, **{k: extra.get(k) or "" for k in EXTRAS}, "Added": datetime.date.today().isoformat(),
         "Instruction": items.instruction(instruction_value) if instruction_value else "", "Status": "open"}
    deferred_items.append({"done": False, "id": iid, "text": text.rstrip(".") + ".", "fields": {k: v for k, v in fields.items() if v}, "order": []})
    return iid

def main():
    parser = argparse.ArgumentParser(prog="deferred.py", description=USAGE, formatter_class=argparse.RawDescriptionHelpFormatter)
    subparsers = parser.add_subparsers(dest="cmd", required=True)
    add_parser = subparsers.add_parser("add"); add_parser.add_argument("wt"); add_parser.add_argument("text"); add_parser.add_argument("--from", dest="src", required=True)
    for field in EXTRAS: add_parser.add_argument(f"--{field.lower()}", dest=field, required=field in REQUIRED)
    add_parser.add_argument("--instruction")
    list_parser = subparsers.add_parser("list"); list_parser.add_argument("wt"); list_parser.add_argument("--open", action="store_true")
    close_parser = subparsers.add_parser("close"); close_parser.add_argument("wt"); close_parser.add_argument("iid"); close_parser.add_argument("--ref")
    close_parser.add_argument("--status", choices=CLOSING_STATUSES, default="fixed")
    reopen_parser = subparsers.add_parser("reopen"); reopen_parser.add_argument("wt"); reopen_parser.add_argument("iid")
    set_parser = subparsers.add_parser("set"); set_parser.add_argument("wt"); set_parser.add_argument("iid"); set_parser.add_argument("instruction"); set_parser.add_argument("--note")
    args = parser.parse_args()
    if args.cmd == "add":
        for field in REQUIRED:
            if not getattr(args, field).strip(): add_parser.error(f"--{field.lower()} must not be blank")
    paths.ensure(args.wt); path = paths.deferred(args.wt); deferred_items = read(path)
    if args.cmd == "add":
        iid = add(deferred_items, args.text, args.src, args.instruction, **{field: getattr(args, field) for field in EXTRAS})
        write(path, deferred_items); print(f"{iid} added to {path}")
    elif args.cmd == "list":
        for item in deferred_items:
            if args.open and item["done"]: continue
            print(f"{'x' if item['done'] else ' '} {item['id']}. {item['text']}  [{'; '.join(item['meta'])}]")
    else:
        item = items.find(deferred_items, args.iid)
        if args.cmd == "set":
            items.set_instruction(item, args.instruction, args.note)
            write(path, deferred_items); print(f"{item['id']}: {item['fields']['Instruction']}")
        else:
            if args.cmd == "close": items.close(item, args.status, args.ref)
            else: items.reopen(item)
            write(path, deferred_items); print(f"{args.iid} {'closed (' + args.status + ')' if args.cmd == 'close' else 'reopened'}")

if __name__ == "__main__": main()
