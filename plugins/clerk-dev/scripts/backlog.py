#!/usr/bin/env python3
import argparse, datetime, re, sys
from atomic_files import read_text, write_atomic
from backlog_ledger import (
    CLEANUP,
    DEFAULT_FROM,
    DETAILS,
    FIELDS,
    FOLLOWUP,
    GONE,
    IDEA,
    IN_PROGRESS,
    KINDS,
    NAMES_A_RECORD,
    NEW,
    NOT_LANDED,
    OPEN_STATUS,
    OUTCOMES,
    OWED,
    OWN_ARGS,
    PRESENT,
    REF_TAKES,
    Reader,
    SECTIONS,
    STATUSES,
    WORDS,
    age_text,
    checkable,
    fate,
    feature_ideas,
    feature_stores,
    hub_store,
    kind_name,
    known_ids,
    load,
    locate,
    main_of,
    matching,
    move,
    owed_cleanups,
    owed_here,
    own_store,
    owner,
    present,
    prose,
    read,
    remote_ref,
    repo_items,
    scope_text,
    write_item,
)
import gitutil, ids, items, markdown_text, paths, record_files, records, stores


def body_text(args):
    parts = [read_text(args.body).strip()] if args.body else []
    parts += [f"## {heading}\n\n{getattr(args, arg).strip()}" for arg, heading in SECTIONS if getattr(args, arg)]
    return "".join(f"\n{part}\n" for part in parts)


def foreign_args(args):
    return [f"--{arg}" for kind, arg_names in OWN_ARGS.items() if kind != args.kind for arg in arg_names if getattr(args, arg)]


def title_of(args):
    return args.title.strip().rstrip(".")


def check_add(args):
    if not title_of(args):
        sys.exit("the title is blank; give the item a title")
    foreign = foreign_args(args)
    if foreign:
        sys.exit(f"{', '.join(foreign)}: not a field of {WORDS[args.kind]}")
    if args.kind == CLEANUP and not (args.trigger or args.removes):
        sys.exit("a cleanup needs --trigger or --removes")
    if args.kind == FOLLOWUP and not args.origin:
        sys.exit('a follow-up needs --origin "<repo> <sha>"')


def target_store(worktree, args, own, scope):
    if args.repo:
        return locate(worktree, args.repo)
    if args.kind == IDEA and scope != NEW:
        return hub_store(worktree, own)
    return own


def create(store, meta, body):
    canonical, refusal = stores.create(store.item_files, meta, body, FIELDS)
    if refusal:
        sys.exit(refusal)
    return canonical


def matched_ref(store, key):
    if not key:
        return ""
    if not present(store, key, "HEAD"):
        sys.exit(f"{key} is not in {store.wt}'s HEAD; give --removes a literal key as it appears in the source, or file with --trigger only")
    return gitutil.git(store.wt, "rev-parse", "--short", "HEAD", check=True)


def add(worktree, args):
    check_add(args)
    own = own_store(worktree)
    scope = args.scope or gitutil.branch_of(record_files.hub(worktree))
    if not scope:
        sys.exit("the hub's HEAD is detached; give --scope <branch>|new")
    store = target_store(worktree, args, own, scope)
    source, finding = records.stored_ids(worktree, [args.src or DEFAULT_FROM, args.finding or ""])
    meta = {
        "kind": args.kind,
        "title": title_of(args),
        "status": OPEN_STATUS if args.kind == IDEA else OWED,
        "scope": scope,
        "repos": ", ".join(markdown_text.comma_list(args.repos)),
        "area": records.slug(args.area) if args.area else "",
        "repo": own.name,
        "branch": gitutil.branch_of(worktree),
        "date": datetime.date.today().isoformat(),
        "from": source,
        **{k: getattr(args, k) or "" for k in OWN_ARGS[CLEANUP] + OWN_ARGS[FOLLOWUP]},
        "finding": finding,
        "matched": matched_ref(store, args.removes),
    }
    return create(store, meta, body_text(args))


def set_status(worktree, text, status, ref=None):
    _, item = load(worktree, text)
    allowed = STATUSES[item["kind"]]
    if status not in allowed:
        sys.exit(f"{item['id']} is {WORDS[item['kind']]}; its statuses are {', '.join(allowed)}")
    if status in REF_TAKES and not ref:
        sys.exit(f"{status} needs --ref: {REF_TAKES[status]}")
    if status in NAMES_A_RECORD:
        ref = records.stored_ids(worktree, [ref])[0]
    item["ref"] = ref if status == IN_PROGRESS else ""
    item["outcome"] = OUTCOMES[status].format(ref) if status in OUTCOMES else ""
    item["status"] = status
    write_item(item)
    return item


def instruct(worktree, text, value, note=None):
    _, item = load(worktree, text)
    if item["kind"] != FOLLOWUP:
        sys.exit(f"{item['id']} is {WORDS[item['kind']]}; only a follow-up takes an instruction")
    item["instruction"] = items.instruction(value) + (f": {note}" if note else "")
    write_item(item)
    return item


def checked_out_at(store, branch):
    return next((wt.path for wt in gitutil.worktrees(store.wt) if wt.branch == branch), None)


PURPOSE = "Purpose"
OUT_OF_SCOPE = "Out of scope:"


def purpose_takes_up(purpose, item_id, known):
    taking_up = "\n".join(line for line in purpose.splitlines() if not line.lstrip("- ").startswith(OUT_OF_SCOPE))
    return item_id in ids.cited(taking_up, known, ids.BL)


def purpose_line(item):
    return f"- {datetime.date.today().isoformat()}. Also takes up {item['id']}: {item['title']} (rescoped onto this branch)."


def purpose_line_pattern(item_id):
    return re.compile(rf"^- \d{{4}}-\d{{2}}-\d{{2}}\. Also takes up {re.escape(item_id)}: .*\(rescoped onto this branch\)\.\n?", re.M)


def read_notes(worktree):
    path = paths.notes(worktree)
    return path, read_text(path, missing="")


def warn(message):
    print(f"warning: {message}", file=sys.stderr)


def name_in_purpose(worktree, store, item, branch):
    """The line saying the item was added to the Purpose of the worktree that has branch checked out; warns when it could not be."""
    target = checked_out_at(store, branch)
    if target is None:
        return warn(f"no worktree has {branch} checked out, so no Purpose names {item['id']}; add it to the branch notes when one does")
    path, notes = read_notes(target)
    if not markdown_text.has_section(notes, PURPOSE):
        return warn(f"{path} has no Purpose section, so it does not name {item['id']}; draft one that does")
    if purpose_takes_up(markdown_text.section(notes, PURPOSE), item["id"], known_ids(feature_stores(worktree))):
        return None
    write_atomic(path, markdown_text.append_to_section(notes, PURPOSE, purpose_line(item)))
    return f"Purpose: added {item['id']} to {path}"


def drop_from_purpose(store, item, branch):
    """The line saying the dated line a rescope onto branch wrote was taken out of its Purpose, or None when there was none."""
    target = checked_out_at(store, branch)
    if target is None:
        return None
    path, notes = read_notes(target)
    kept = purpose_line_pattern(item["id"]).sub("", notes)
    if kept == notes:
        return None
    write_atomic(path, kept)
    return f"Purpose: removed {item['id']} from {path}"


def rescope_command(worktree, text, scope):
    """Rescope the item, keeping the Purpose of the branches it leaves and joins in step."""
    store, item = load(worktree, text)
    left = item.get("scope", "")
    move(item, scope)
    lines = [f"{item['id']} scoped to {scope}"]
    if left not in ("", NEW, scope):
        lines.append(drop_from_purpose(store, item, left))
    if scope != NEW:
        lines.append(name_in_purpose(worktree, store, item, scope))
    return [line for line in lines if line]


def grep_line(store, ref, item):
    state = {PRESENT: f"still present on {ref}", GONE: f"gone from {ref}", NOT_LANDED: f"absent from {ref}, but its code has not landed on {ref}"}[
        fate(store, ref, item)
    ]
    progress = f" (in progress: {item['ref']})" if item.get("ref") else ""
    return f"{item['id']} {item.get('title', '')}: {item['removes']} {state}{progress}"


def trigger_line(item):
    age = age_text(item)
    aged = f", {age}" if age else ""
    unchecked = f", {item['removes']} not checkable" if item.get("removes") else ""
    return f"{item['id']} {item.get('title', '')}: trigger: {item.get('trigger') or 'none'}{aged}{unchecked}"


def fetch_line(store):
    fetched = records.last_fetch(gitutil.common_dir(store.wt))
    return f"last fetch: {fetched[0]} ({fetched[1]})" if fetched else "last fetch: none (no FETCH_HEAD)"


def check(worktree, text=None):
    if text:
        store, item = load(worktree, text)
        if item["kind"] != CLEANUP:
            sys.exit(f"{item['id']} is {WORDS[item['kind']]}; check looks at cleanups")
        cleanups = [item]
    else:
        reader = Reader(worktree)
        store = reader.own
        cleanups = owed_cleanups(reader, store)
    ref = remote_ref(main_of(store)) if any(map(checkable, cleanups)) else ""
    lines = [grep_line(store, ref, item) if checkable(item) else trigger_line(item) for item in cleanups]
    return lines + [fetch_line(store)]


def source(item):
    return item.get("origin") if item.get("kind") == FOLLOWUP else item.get("from")


def field(item, arg):
    return prose(item, arg) if arg in dict(SECTIONS) else item.get(arg, "")


def details(item):
    values = ((arg, field(item, arg)) for arg in DETAILS.get(item.get("kind"), ()))
    return [f"  {arg}: {value}" for arg, value in values if value]


def line(item):
    tail = [f"area {item['area']}"] if item.get("area") else []
    if age := age_text(item):
        tail.append(age)
    if source(item):
        tail.append(f"from {source(item)}")
    if item["orphaned"]:
        tail.append(scope_text(item))
    if item.get("touches"):
        tail.append(f"owned by {owner(item)}, also touches {item['touches']}")
    return f"{item['id']} {item['kind']} {item['status']} {item.get('scope', '')}: {item.get('title', '')}" + (f"  [{'; '.join(tail)}]" if tail else "")


def listing(reader, args):
    if args.owed:
        return owed_here(reader, FOLLOWUP, args.all)
    if args.parked:
        return feature_ideas(reader.wt, args.all, reader)
    if args.repo:
        return matching(repo_items(reader, args.repo), args.kind, args.scope, args.all)
    return read(reader, args.kind, args.scope, args.all)


TABLE_HEAD = ["id", "kind", "title", "scope"]


def item_table(worktree, found):
    known = known_ids(feature_stores(worktree))
    rows = [[ids.short(item["id"], known), kind_name(item), item.get("title", ""), item.get("scope", "")] for item in found]
    return markdown_text.table(TABLE_HEAD, rows)


def named_items(worktree, texts):
    found = {}
    for text in texts:
        item = load(worktree, text)[1]
        found.setdefault(item["id"], item)
    return list(found.values())


def main():
    parser = argparse.ArgumentParser(
        description="The repository's backlog, <git common dir>/clerk-dev/backlog/: ideas, cleanups, and follow-ups as one file per item, BL-<number>.md, with the id <repo>::BL-<number> (api::BL-k3f9xa2). A command takes an item's id as typed: a prefix of at least four characters of the number that names one item of the feature's backlogs (bl-k3f9), or the whole id of an item elsewhere."
    )
    subparsers = parser.add_subparsers(dest="cmd", required=True)
    add_parser = subparsers.add_parser("add")
    add_parser.add_argument("wt")
    add_parser.add_argument("title")
    add_parser.add_argument("--kind", required=True, choices=KINDS)
    add_parser.add_argument("--scope", help="<branch>|new; defaults to the hub's branch")
    add_parser.add_argument("--repos", help="other repositories it touches, comma-separated")
    add_parser.add_argument("--area")
    add_parser.add_argument(
        "--from",
        dest="src",
        help=f"the record, finding, or session it came from; text that names one id of the feature is stored as that id (default: {DEFAULT_FROM})",
    )
    add_parser.add_argument("--body", help="a file holding the body, written under the heading")
    for kind, arg_names in OWN_ARGS.items():
        for arg in arg_names:
            add_parser.add_argument(
                f"--{arg}",
                help=f"{kind} only"
                + (": the finding it came from, as F-k3f9; text that names one id of the feature is stored as that id" if arg == "finding" else ""),
            )
    add_parser.add_argument("--repo", help="file into this repository's backlog, from the workspace manifest or the registry")
    list_parser = subparsers.add_parser("list")
    list_parser.add_argument("wt")
    list_parser.add_argument("--kind", choices=KINDS)
    list_parser.add_argument("--scope")
    list_parser.add_argument("--all", action="store_true")
    list_parser.add_argument("--repo")
    view = list_parser.add_mutually_exclusive_group()
    view.add_argument("--owed", action="store_true", help="the follow-ups this branch owes: scoped to its branch, without new work or orphans")
    view.add_argument("--parked", action="store_true", help="the feature's parked ideas: scoped to the hub's branch, as status counts them")
    list_parser.add_argument(
        "--full", action="store_true", help="each item's own fields under its line: why and when, trigger and removes, contract, finding, and instruction"
    )
    table_parser = subparsers.add_parser("table")
    table_parser.add_argument("wt")
    table_parser.add_argument(
        "iids", nargs="+", metavar="iid", help="the items to list, as typed, such as the ids add printed; an id given twice is listed once"
    )
    for command in ("show", "path"):
        command_parser = subparsers.add_parser(command)
        command_parser.add_argument("wt")
        command_parser.add_argument("iid")
    set_parser = subparsers.add_parser("set")
    set_parser.add_argument("wt")
    set_parser.add_argument("iid")
    set_parser.add_argument("status")
    set_parser.add_argument(
        "--ref",
        help="; ".join(f"for {status}, {takes}" for status, takes in REF_TAKES.items()),
    )
    instruct_parser = subparsers.add_parser("instruct")
    instruct_parser.add_argument("wt")
    instruct_parser.add_argument("iid")
    instruct_parser.add_argument("instruction")
    instruct_parser.add_argument("--note")
    rescope_parser = subparsers.add_parser("rescope")
    rescope_parser.add_argument("wt")
    rescope_parser.add_argument("iid")
    rescope_parser.add_argument("scope")
    check_parser = subparsers.add_parser("check")
    check_parser.add_argument("wt")
    check_parser.add_argument("iid", nargs="?")
    args = parser.parse_args()
    if args.cmd == "add":
        print(add(args.wt, args))
    elif args.cmd == "list":
        if (args.owed or args.parked) and (args.kind or args.scope or args.repo):
            sys.exit("--owed and --parked take no --kind, --scope, or --repo")
        reader = Reader(args.wt)
        for item in listing(reader, args):
            print("\n".join([line(item)] + (details(item) if args.full else [])))
        for problem in reader.problems:
            print(problem, file=sys.stderr)
    elif args.cmd == "table":
        print("\n".join(item_table(args.wt, named_items(args.wt, args.iids))))
    elif args.cmd == "show":
        sys.stdout.write(read_text(load(args.wt, args.iid)[1]["path"]))
    elif args.cmd == "path":
        print(load(args.wt, args.iid)[1]["path"])
    elif args.cmd == "set":
        item = set_status(args.wt, args.iid, args.status, args.ref)
        print(f"{item['id']} {item['status']}" + (f" ({item['outcome']})" if item.get("outcome") else f" ({item['ref']})" if item.get("ref") else ""))
    elif args.cmd == "instruct":
        item = instruct(args.wt, args.iid, args.instruction, args.note)
        print(f"{item['id']}: {item['instruction']}")
    elif args.cmd == "rescope":
        print("\n".join(rescope_command(args.wt, args.iid, args.scope)))
    elif args.cmd == "check":
        print("\n".join(check(args.wt, args.iid)))


if __name__ == "__main__":
    main()
