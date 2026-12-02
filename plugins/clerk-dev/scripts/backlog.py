#!/usr/bin/env python3
import argparse, datetime, os, re, sys
from typing import NamedTuple
import gitutil, ids, paths, records
import config

items = records.load_script("items.py")

IDEA, CLEANUP, FOLLOWUP = "idea", "cleanup", "followup"
KINDS = (IDEA, CLEANUP, FOLLOWUP)
NEW = "new"
OPEN_STATUS, OWED, IN_PROGRESS, ADOPTED, DONE, DROPPED = "open", "owed", "in-progress", "adopted", "done", "dropped"
STATUSES = {IDEA: (OPEN_STATUS, ADOPTED, DROPPED), CLEANUP: (OWED, IN_PROGRESS, DONE, DROPPED), FOLLOWUP: (OWED, IN_PROGRESS, DONE, DROPPED)}
OPEN = (OPEN_STATUS, OWED, IN_PROGRESS)
OUTCOMES = {ADOPTED: "adopted as {}", DONE: "done in {}", DROPPED: "dropped: {}"}
NAMES = {IDEA: "idea", CLEANUP: "cleanup", FOLLOWUP: "follow-up"}
WORDS = {kind: ("an " if name[0] in "aeiou" else "a ") + name for kind, name in NAMES.items()}
FIELDS = ("id", "kind", "title", "status", "scope", "repos", "area", "repo", "branch", "date", "from",
          "trigger", "removes", "matched", "origin", "contract", "finding", "instruction", "ref", "outcome")
PROVENANCE = ("repo", "branch", "date", "from")
OWN_ARGS = {IDEA: ("why", "when"), CLEANUP: ("trigger", "removes"), FOLLOWUP: ("origin", "contract", "finding")}
SECTIONS = (("why", "Why"), ("when", "When"))
DETAILS = {**OWN_ARGS, FOLLOWUP: ("contract", "finding", "instruction")}
DEFAULT_FROM = "this session"
FILE_RE = re.compile(r"^(\d+)\.md$")
DETACHED = "HEAD"
REMOTE = "origin/"

class Store(NamedTuple):
    name: str
    wt: str
    dir: str

def backlog_dir(worktree): return os.path.join(records.repo_dir(worktree), "backlog") if gitutil.common_dir(worktree) else ""

def branch_of(worktree):
    branch = gitutil.branch_name(worktree)
    return "" if branch == DETACHED else branch

def store_of(worktree, name): return Store(name, os.path.abspath(worktree), backlog_dir(worktree))

def own_store(worktree):
    _, repos = records.workspace(worktree)
    return store_of(worktree, records.this_repo(worktree, repos))

def hub_store(worktree, own):
    hub_dir = records.hub(worktree)
    if gitutil.common_dir(hub_dir) == gitutil.common_dir(worktree): return own
    _, repos = records.workspace(worktree)
    return store_of(hub_dir, records.this_repo(hub_dir, repos))

def registry_store(repo):
    store = store_of(repo.checkout, repo.name)
    return store if store.dir else None

def locate(worktree, name):
    _, repos = records.workspace(worktree)
    row = store_of(repos[name], name) if repos.get(name) else None
    if row and row.dir: return row
    if not os.path.exists(config.path()): sys.exit(config.MISSING.format(config.path()))
    repo = config.by_name(config.load(), name)
    store = registry_store(repo) if repo else None
    if not store: sys.exit(f"repository {name} is not in the workspace manifest ({paths.workspace(worktree)}) or {config.path()}" + (f", and {repo.checkout} is not a git checkout" if repo else ""))
    return store

def same_store(left, right): return os.path.realpath(left.dir) == os.path.realpath(right.dir)

def split_id(text):
    parsed = ids.parse(ids.normalize(text))
    if not parsed or parsed.kind != ids.BACKLOG: sys.exit(f"{text} is not a backlog id (BL-n or <repo>:BL-n)")
    return parsed.repo, ids.item(ids.BACKLOG, parsed.n)

def qualify(store, own, iid): return ids.qualified(None if same_store(store, own) else store.name, iid)

def item_path(store, number): return os.path.join(store.dir, f"{number:03d}.md")

def holds(store, number): return bool(store.dir) and os.path.exists(item_path(store, number))

def numbers(store):
    if not os.path.isdir(store.dir): return []
    return sorted(int(match.group(1)) for match in map(FILE_RE.match, os.listdir(store.dir)) if match)

def read_item(path):
    meta, body = records.parse(path)
    return {**meta, "body": body}

def prose(item, arg): return re.sub(r"\s+", " ", records.body_section(item.get("body", ""), dict(SECTIONS)[arg])).rstrip(".")

def kind_name(item): return NAMES.get(item.get("kind"), item.get("kind", ""))

def write_item(path, item):
    records.write_atomic(path, records.render(item, item["body"], FIELDS))

def branches(worktree):
    checked_out = {linked.branch for linked in gitutil.worktrees(worktree, check=True) if linked.branch}
    local = gitutil.git(worktree, "for-each-ref", "--format=%(refname:short)", "refs/heads/", check=True).splitlines()
    return checked_out | set(local)

class Reader:
    def __init__(self, worktree):
        self.wt = worktree
        self.own = own_store(worktree)
        self.own_branch = branch_of(worktree)
        self.branches = {}

    def exists(self, store, branch):
        if branch == self.own_branch and same_store(store, self.own): return True
        if store.wt not in self.branches: self.branches[store.wt] = branches(store.wt)
        return branch in self.branches[store.wt]

    def items(self, store):
        out = []
        for number in numbers(store):
            item = read_item(item_path(store, number))
            scope = item.get("scope", "")
            item.update(owner=store.name, qualified=qualify(store, self.own, item.get("id", ids.item(ids.BACKLOG, number))),
                      orphaned=bool(scope) and scope != NEW and not self.exists(store, scope))
            out.append(item)
        return out

def touched(item, names): return next((repo for repo in map(str.strip, item.get("repos", "").split(",")) if repo in names), None)

def touching(its, names):
    for item in its:
        name = touched(item, names)
        if name: yield {**item, "touches": name}

def not_in(found, its):
    known = {os.path.realpath(item["path"]) for item in found}
    return [item for item in its if os.path.realpath(item["path"]) not in known]

def my_names(reader, cfg):
    own_repo = config.by_common_dir(cfg, gitutil.common_dir(reader.wt))
    return {reader.own.name} | ({own_repo.name} if own_repo else set())

def is_open(item): return item.get("status") in OPEN

def scoped(reader, store, kind, branch):
    if not branch: return []
    return [item for item in reader.items(store) if item.get("kind") == kind and item.get("scope") == branch]

def feature_ideas(worktree, include_closed=False):
    reader = Reader(worktree)
    hub = hub_store(worktree, reader.own)
    return [item for item in scoped(reader, hub, IDEA, branch_of(hub.wt)) if include_closed or is_open(item)]

def owed_followups(worktree, include_closed=False):
    reader = Reader(worktree)
    return [item for item in scoped(reader, reader.own, FOLLOWUP, reader.own_branch) if include_closed or is_open(item)]

def matching(found, kind=None, scope=None, include_closed=False):
    return [item for item in found
            if (kind is None or item.get("kind") == kind)
            and (scope is None or item["orphaned"] or item.get("scope") == scope)
            and (include_closed or is_open(item))]

def repo_items(worktree, name): return Reader(worktree).items(locate(worktree, name))

def read(worktree, kind=None, scope=None, include_closed=False):
    reader = Reader(worktree)
    hub = hub_store(worktree, reader.own)
    branch = branch_of(hub.wt)
    views = (scope,) if scope else (NEW, branch, reader.own_branch)
    in_view = lambda item: include_closed or item["orphaned"] or item.get("scope") in views
    found = [item for item in reader.items(reader.own) if in_view(item)]
    if kind in (None, IDEA) and not same_store(hub, reader.own):
        found += scoped(reader, hub, IDEA, branch)
    if kind != FOLLOWUP:
        cfg = config.load()
        mine = my_names(reader, cfg)
        for other in cfg.repos:
            store = registry_store(other)
            if store and not same_store(store, reader.own): found += not_in(found, touching(reader.items(store), mine))
    return matching(found, kind, scope, include_closed)

def stores_for(worktree, repo, own):
    if repo: return [locate(worktree, repo)]
    hub = hub_store(worktree, own)
    return [own] if same_store(hub, own) else [own, hub]

def find_in(worktree, text):
    repo, iid = split_id(text)
    own = own_store(worktree)
    stores = stores_for(worktree, repo, own)
    held = [store for store in stores if holds(store, ids.number(iid))]
    if not held: sys.exit(f"{qualify(stores[0], own, iid)} not found in {' or '.join(store.dir or store.wt for store in stores)}")
    if len(held) > 1: sys.exit(f"{iid} is in more than one backlog; name one: {' or '.join(ids.qualified(store.name, iid) for store in held)}")
    return held[0], own, item_path(held[0], ids.number(iid))

def lookup(worktree, text): return read_item(find_in(worktree, text)[2])

def load(worktree, text):
    store, own, path = find_in(worktree, text)
    item = read_item(path)
    return store, path, item, qualify(store, own, item["id"])

def body_text(args):
    parts = [open(args.body, encoding="utf-8").read().strip()] if args.body else []
    parts += [f"## {heading}\n\n{getattr(args, arg).strip()}" for arg, heading in SECTIONS if getattr(args, arg)]
    return "".join(f"\n{part}\n" for part in parts)

def foreign_args(args):
    return [f"--{arg}" for kind, arg_names in OWN_ARGS.items() if kind != args.kind for arg in arg_names if getattr(args, arg)]

def title_of(args): return args.title.strip().rstrip(".")

def check_add(args):
    if not title_of(args): sys.exit("the title is blank; give the item a title")
    foreign = foreign_args(args)
    if foreign: sys.exit(f"{', '.join(foreign)}: not a field of {WORDS[args.kind]}")
    if args.kind == CLEANUP and not (args.trigger or args.removes): sys.exit("a cleanup needs --trigger or --removes")
    if args.kind == FOLLOWUP and not args.origin: sys.exit("a follow-up needs --origin \"<repo> <sha>\"")

def target_store(worktree, args, own, scope):
    if args.repo: return locate(worktree, args.repo)
    if args.kind == IDEA and scope != NEW: return hub_store(worktree, own)
    return own

def create(store, meta, body):
    if not store.dir: sys.exit(f"{store.wt} is not a git checkout, so {store.name} has no backlog there")
    os.makedirs(store.dir, exist_ok=True)
    number = (numbers(store) or [0])[-1] + 1
    while True:
        meta["id"] = ids.item(ids.BACKLOG, number)
        path = item_path(store, number)
        try:
            file_descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            number += 1; continue
        with os.fdopen(file_descriptor, "w", encoding="utf-8") as f:
            f.write(records.render(meta, f"\n# {meta['id']}. {meta['title']}\n{body}", FIELDS))
        return meta["id"], path

def matched_ref(store, key):
    if not key: return ""
    if not present(store, key, "HEAD"): sys.exit(f"{key} is not in {store.wt}'s HEAD; give --removes a literal key as it appears in the source, or file with --trigger only")
    return gitutil.git(store.wt, "rev-parse", "--short", "HEAD", check=True)

def add(worktree, args):
    check_add(args)
    own = own_store(worktree)
    scope = args.scope or branch_of(records.hub(worktree))
    if not scope: sys.exit("the hub's HEAD is detached; give --scope <branch>|new")
    store = target_store(worktree, args, own, scope)
    meta = {"kind": args.kind, "title": title_of(args), "status": OPEN_STATUS if args.kind == IDEA else OWED, "scope": scope,
            "repos": ", ".join(repo.strip() for repo in (args.repos or "").split(",") if repo.strip()), "area": records.slug(args.area) if args.area else "",
            "repo": own.name, "branch": gitutil.branch_name(worktree), "date": datetime.date.today().isoformat(), "from": args.src or DEFAULT_FROM,
            **{k: getattr(args, k) or "" for k in OWN_ARGS[CLEANUP] + OWN_ARGS[FOLLOWUP]}, "matched": matched_ref(store, args.removes)}
    iid, _ = create(store, meta, body_text(args))
    return qualify(store, own, iid)

def set_status(worktree, text, status, ref=None):
    store, path, item, qualified = load(worktree, text)
    allowed = STATUSES[item["kind"]]
    if status not in allowed: sys.exit(f"{qualified} is {WORDS[item['kind']]}; its statuses are {', '.join(allowed)}")
    if status in OUTCOMES or status == IN_PROGRESS:
        if not ref: sys.exit(f"{status} needs --ref")
    item["ref"] = ref if status == IN_PROGRESS else ""
    item["outcome"] = OUTCOMES[status].format(ref) if status in OUTCOMES else ""
    item["status"] = status
    write_item(path, item)
    return qualified, item

def instruct(worktree, text, value, note=None):
    _, path, item, qualified = load(worktree, text)
    if item["kind"] != FOLLOWUP: sys.exit(f"{qualified} is {WORDS[item['kind']]}; only a follow-up takes an instruction")
    item["instruction"] = items.instruction(value) + (f": {note}" if note else "")
    write_item(path, item)
    return qualified, item["instruction"]

def rescope(worktree, text, scope):
    _, path, item, qualified = load(worktree, text)
    item["scope"] = scope
    write_item(path, item)
    return qualified

def days_old(item):
    try: return (datetime.date.today() - datetime.date.fromisoformat(item.get("date", ""))).days
    except ValueError: return None

def configured_main(store):
    repo = config.by_common_dir(config.load(), gitutil.common_dir(store.wt))
    return repo.main if repo else ""

def main_of(store):
    main = configured_main(store) or gitutil.remote_main(store.wt).removeprefix(REMOTE)
    if not main: sys.exit(f"no remote main in {store.wt} (no origin/HEAD, origin/main, or origin/master); run git remote set-head origin --auto there, or register the repository with its main branch in {config.path()}")
    return main

def remote_ref(main): return REMOTE + main

def present(store, key, ref):
    args = ("grep", "-F", "-q", "-e", key, ref)
    result = gitutil.git_run(store.wt, *args)
    if result.returncode > 1: sys.exit(gitutil.git_failure(store.wt, args, result))
    return result.returncode == 0

def removed(store, main, item): return not present(store, item["removes"], remote_ref(main))

def checkable(item): return bool(item.get("removes") and item.get("matched"))

def grep_line(store, main, item):
    state = f"gone from {remote_ref(main)}" if removed(store, main, item) else f"still present on {remote_ref(main)}"
    progress = f" (in progress: {item['ref']})" if item.get("ref") else ""
    return f"{item['qualified']} {item.get('title', '')}: {item['removes']} {state}{progress}"

def trigger_line(item):
    age = days_old(item)
    aged = f", {age} day{'' if age == 1 else 's'} old" if age is not None else ""
    unchecked = f", {item['removes']} not checkable" if item.get("removes") else ""
    return f"{item['qualified']} {item.get('title', '')}: trigger: {item.get('trigger') or 'none'}{aged}{unchecked}"

def fetch_line(store):
    fetched = records.last_fetch(gitutil.common_dir(store.wt))
    return f"last fetch: {fetched[0]} ({fetched[1]})" if fetched else "last fetch: none (no FETCH_HEAD)"

def owed_cleanups(reader, store):
    return [item for item in reader.items(store) if item.get("kind") == CLEANUP and is_open(item)]

def gone_cleanups(reader):
    greppable = [item for item in owed_cleanups(reader, reader.own) if checkable(item)]
    main = main_of(reader.own) if greppable else ""
    return main, [item for item in greppable if removed(reader.own, main, item)]

def check(worktree, text=None):
    reader = Reader(worktree)
    if text:
        store, path, item, qualified = load(worktree, text)
        if item["kind"] != CLEANUP: sys.exit(f"{qualified} is {WORDS[item['kind']]}; check looks at cleanups")
        cleanups = [item for item in reader.items(store) if item["path"] == path]
    else:
        store = reader.own
        cleanups = owed_cleanups(reader, store)
    main = main_of(store) if any(map(checkable, cleanups)) else ""
    lines = [grep_line(store, main, item) if checkable(item) else trigger_line(item) for item in cleanups]
    return lines + [fetch_line(store)]

def source(item): return item.get("origin") if item.get("kind") == FOLLOWUP else item.get("from")

def field(item, arg): return prose(item, arg) if arg in dict(SECTIONS) else item.get(arg, "")

def details(item):
    values = ((arg, field(item, arg)) for arg in DETAILS.get(item.get("kind"), ()))
    return [f"  {arg}: {value}" for arg, value in values if value]

def line(item):
    tail = [f"area {item['area']}"] if item.get("area") else []
    if source(item): tail.append(f"from {source(item)}")
    if item["orphaned"]: tail.append(f"from {item['scope']}, branch gone")
    if item.get("touches"): tail.append(f"owned by {item['owner']}, also touches {item['touches']}")
    return f"{item['qualified']} {item['kind']} {item['status']} {item.get('scope', '')}: {item.get('title', '')}" + (f"  [{'; '.join(tail)}]" if tail else "")

def listing(args):
    if args.owed: return owed_followups(args.wt, args.all)
    if args.parked: return feature_ideas(args.wt, args.all)
    if args.repo: return matching(repo_items(args.wt, args.repo), args.kind, args.scope, args.all)
    return read(args.wt, args.kind, args.scope, args.all)

def main():
    parser = argparse.ArgumentParser(description="The repository's backlog, <git common dir>/clerk-dev/backlog/: ideas, cleanups, and follow-ups as one file per item, BL-n per repository, <repo>:BL-n from elsewhere.")
    subparsers = parser.add_subparsers(dest="cmd", required=True)
    add_parser = subparsers.add_parser("add"); add_parser.add_argument("wt"); add_parser.add_argument("title"); add_parser.add_argument("--kind", required=True, choices=KINDS)
    add_parser.add_argument("--scope", help="<branch>|new; defaults to the hub's branch"); add_parser.add_argument("--repos", help="other repositories it touches, comma-separated")
    add_parser.add_argument("--area"); add_parser.add_argument("--from", dest="src", help=f"the record, finding, or session it came from (default: {DEFAULT_FROM})")
    add_parser.add_argument("--body", help="a file holding the body, written under the heading")
    for kind, arg_names in OWN_ARGS.items():
        for arg in arg_names: add_parser.add_argument(f"--{arg}", help=f"{kind} only")
    add_parser.add_argument("--repo", help="file into this repository's backlog, from the workspace manifest or the registry")
    list_parser = subparsers.add_parser("list"); list_parser.add_argument("wt"); list_parser.add_argument("--kind", choices=KINDS); list_parser.add_argument("--scope"); list_parser.add_argument("--all", action="store_true"); list_parser.add_argument("--repo")
    view = list_parser.add_mutually_exclusive_group()
    view.add_argument("--owed", action="store_true", help="the follow-ups this branch owes: scoped to its branch, without new work or orphans")
    view.add_argument("--parked", action="store_true", help="the feature's parked ideas: scoped to the hub's branch, as status counts them")
    list_parser.add_argument("--full", action="store_true", help="each item's own fields under its line: why and when, trigger and removes, contract, finding, and instruction")
    for command in ("show", "path"): command_parser = subparsers.add_parser(command); command_parser.add_argument("wt"); command_parser.add_argument("iid")
    set_parser = subparsers.add_parser("set"); set_parser.add_argument("wt"); set_parser.add_argument("iid"); set_parser.add_argument("status"); set_parser.add_argument("--ref")
    instruct_parser = subparsers.add_parser("instruct"); instruct_parser.add_argument("wt"); instruct_parser.add_argument("iid"); instruct_parser.add_argument("instruction"); instruct_parser.add_argument("--note")
    rescope_parser = subparsers.add_parser("rescope"); rescope_parser.add_argument("wt"); rescope_parser.add_argument("iid"); rescope_parser.add_argument("scope")
    check_parser = subparsers.add_parser("check"); check_parser.add_argument("wt"); check_parser.add_argument("iid", nargs="?")
    args = parser.parse_args()
    if args.cmd == "add": print(add(args.wt, args))
    elif args.cmd == "list":
        if (args.owed or args.parked) and (args.kind or args.scope or args.repo): sys.exit("--owed and --parked take no --kind, --scope, or --repo")
        for item in listing(args): print("\n".join([line(item)] + (details(item) if args.full else [])))
    elif args.cmd == "show": sys.stdout.write(open(find_in(args.wt, args.iid)[2], encoding="utf-8").read())
    elif args.cmd == "path": print(find_in(args.wt, args.iid)[2])
    elif args.cmd == "set":
        qualified, item = set_status(args.wt, args.iid, args.status, args.ref)
        print(f"{qualified} {item['status']}" + (f" ({item['outcome']})" if item.get("outcome") else f" ({item['ref']})" if item.get("ref") else ""))
    elif args.cmd == "instruct":
        qualified, instruction = instruct(args.wt, args.iid, args.instruction, args.note); print(f"{qualified}: {instruction}")
    elif args.cmd == "rescope": print(f"{rescope(args.wt, args.iid, args.scope)} scoped to {args.scope}")
    elif args.cmd == "check": print("\n".join(check(args.wt, args.iid)))

if __name__ == "__main__": main()
