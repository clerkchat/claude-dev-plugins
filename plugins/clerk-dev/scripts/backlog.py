#!/usr/bin/env python3
import argparse, datetime, os, re, sys
from typing import NamedTuple
import gitutil, ids, items, markdown_text, paths, records
import config

IDEA, CLEANUP, FOLLOWUP = "idea", "cleanup", "followup"
KINDS = (IDEA, CLEANUP, FOLLOWUP)
NEW = "new"
PRESENT, GONE, NOT_LANDED = "present", "gone", "not landed"
OPEN_STATUS, OWED, IN_PROGRESS, ADOPTED, DONE, DROPPED = "open", "owed", "in-progress", "adopted", "done", "dropped"
STATUSES = {IDEA: (OPEN_STATUS, ADOPTED, DROPPED), CLEANUP: (OWED, IN_PROGRESS, DONE, DROPPED), FOLLOWUP: (OWED, IN_PROGRESS, DONE, DROPPED)}
OPEN = (OPEN_STATUS, OWED, IN_PROGRESS)
OUTCOMES = {ADOPTED: "adopted as {}", DONE: "done in {}", DROPPED: "dropped: {}"}
NAMES_A_RECORD = (ADOPTED, IN_PROGRESS)
REF_TAKES = {
    ADOPTED: "the record it was adopted as, such as DEC-x7qa",
    IN_PROGRESS: "the record or branch building it, such as BRIEF-4tn8",
    DONE: "the commit that did it, as typed",
    DROPPED: "the reason, as free text",
}
NAMES = {IDEA: "idea", CLEANUP: "cleanup", FOLLOWUP: "follow-up"}
WORDS = {kind: ("an " if name[0] in "aeiou" else "a ") + name for kind, name in NAMES.items()}
FIELDS = (
    "id",
    "created",
    "kind",
    "title",
    "status",
    "scope",
    "repos",
    "area",
    "repo",
    "branch",
    "date",
    "from",
    "trigger",
    "removes",
    "matched",
    "origin",
    "contract",
    "finding",
    "instruction",
    "ref",
    "outcome",
)
PROVENANCE = ("repo", "branch", "date", "from")
OWN_ARGS = {IDEA: ("why", "when"), CLEANUP: ("trigger", "removes"), FOLLOWUP: ("origin", "contract", "finding")}
SECTIONS = (("why", "Why"), ("when", "When"))
DETAILS = {**OWN_ARGS, FOLLOWUP: ("contract", "finding", "instruction")}
DEFAULT_FROM = "this session"
ITEM_FILE = re.compile(rf"{ids.BL}-(?P<number>{ids.NUMBER})\.md")
REMOTE = "origin/"
WORD_CHARS = "A-Za-z0-9_"
ERE_SPECIAL = set("\\.[]()*+?{}|^$")


class Store(NamedTuple):
    name: str
    wt: str
    dir: str


def backlog_dir(worktree):
    return os.path.join(paths.repo_dir(worktree), "backlog") if gitutil.common_dir(worktree) else ""


def store_of(worktree, name):
    return Store(name, os.path.abspath(worktree), backlog_dir(worktree))


def own_store(worktree):
    return store_of(worktree, config.repo_of(worktree).name)


def hub_store(worktree, own):
    hub_dir = records.hub(worktree)
    if gitutil.common_dir(hub_dir) == gitutil.common_dir(worktree):
        return own
    return own_store(hub_dir)


def registry_store(repo):
    store = store_of(repo.checkout, repo.name)
    return store if store.dir else None


def locate(worktree, name):
    _, repos = records.workspace(worktree)
    row = store_of(repos[name], name) if repos.get(name) else None
    if row and row.dir:
        return row
    known_in = f"the workspace manifest ({paths.workspace(worktree)}) or {config.path()}"
    return registry_store(config.registered_or_exit(name, known_in))


def same_store(left, right):
    return os.path.realpath(left.dir) == os.path.realpath(right.dir)


def item_id(store, number):
    return ids.repository_id(store.name, ids.BL, number)


def item_path(store, canonical):
    return os.path.join(store.dir, f"{ids.local(canonical)}.md")


def store_files(store):
    return sorted(filename for filename in os.listdir(store.dir) if filename.endswith(".md")) if store.dir and os.path.isdir(store.dir) else []


def store_ids(store):
    """The backlog ids a store's file names give, without reading a file."""
    return [item_id(store, match["number"]) for match in map(ITEM_FILE.fullmatch, store_files(store)) if match]


def read_item(path):
    try:
        meta, body = records.parse(path)
    except (OSError, UnicodeDecodeError) as e:
        return {"path": path, "unreadable": type(e).__name__}
    return {**meta, "body": body}


def item_problem(store, item):
    """Why a file of a store is not read as an item, or None when it is."""
    filename = os.path.basename(item["path"])
    match = ITEM_FILE.fullmatch(filename)
    if item.get("unreadable"):
        return f"{filename} in {store.dir} cannot be read ({item['unreadable']}); it is left out of the backlog"
    if not match:
        return f"{filename} in {store.dir} is not named {ids.BL}-<number>.md, so it is not an item; it is left out of the backlog"
    named = item_id(store, match["number"])
    if item.get("id") != named:
        return f"{filename} in {store.dir} has the id {item.get('id') or 'none'}, not {named}, the id its name gives; it is left out of the backlog"
    if not ids.is_created(item.get("created")):
        return f"{filename} in {store.dir} has no created time in the form {records.CREATED_FORM}, so it has no place in the backlog; it is left out of the backlog"
    return None


class StoreRead(NamedTuple):
    items: list
    problems: list


def read_store(store):
    """A store's items in order, and one line for each other .md file there saying what is wrong with it."""
    found, problems = [], []
    for filename in store_files(store):
        path = os.path.join(store.dir, filename)
        item = read_item(path) if ITEM_FILE.fullmatch(filename) else {"path": path}
        problem = item_problem(store, item)
        if problem:
            problems.append(problem)
        else:
            found.append(item)
    return StoreRead(sorted(found, key=lambda item: records.order(item["created"], item["id"])), problems)


def owner(item):
    return ids.parse(item["id"]).repo


def prose(item, arg):
    return re.sub(r"\s+", " ", markdown_text.body_section(item.get("body", ""), dict(SECTIONS)[arg])).rstrip(".")


def kind_name(item):
    return NAMES.get(item.get("kind"), item.get("kind", ""))


def write_item(item):
    records.write_atomic(item["path"], records.render(item, item["body"], FIELDS))


def branches(worktree):
    checked_out = {linked.branch for linked in gitutil.worktrees(worktree, check=True) if linked.branch}
    local = gitutil.git(worktree, "for-each-ref", "--format=%(refname:short)", "refs/heads/", check=True).splitlines()
    return checked_out | set(local)


class Reader:
    def __init__(self, worktree):
        self.wt = worktree
        self.own = own_store(worktree)
        self.own_branch = gitutil.branch_of(worktree)
        self.branches = {}
        self.problems = {}

    def exists(self, store, branch):
        if branch == self.own_branch and same_store(store, self.own):
            return True
        if store.wt not in self.branches:
            self.branches[store.wt] = branches(store.wt)
        return branch in self.branches[store.wt]

    def items(self, store):
        found, problems = read_store(store)
        self.problems.update(dict.fromkeys(problems))
        for item in found:
            scope = item.get("scope", "")
            item["orphaned"] = bool(scope) and scope != NEW and not self.exists(store, scope)
        return found


def touched(item, names):
    return next((repo for repo in map(str.strip, item.get("repos", "").split(",")) if repo in names), None)


def touching(its, names):
    for item in its:
        name = touched(item, names)
        if name:
            yield {**item, "touches": name}


def not_in(found, its):
    known = {os.path.realpath(item["path"]) for item in found}
    return [item for item in its if os.path.realpath(item["path"]) not in known]


def is_open(item):
    return item.get("status") in OPEN


def scoped(reader, store, kind, branch):
    if not branch:
        return []
    return [item for item in reader.items(store) if item.get("kind") == kind and item.get("scope") == branch]


def feature_ideas(worktree, include_closed=False, reader=None):
    reader = reader or Reader(worktree)
    hub = hub_store(reader.wt, reader.own)
    return [item for item in scoped(reader, hub, IDEA, gitutil.branch_of(hub.wt)) if include_closed or is_open(item)]


def owed_here(reader, kind, include_closed=False):
    return [item for item in scoped(reader, reader.own, kind, reader.own_branch) if include_closed or is_open(item)]


def owed_followups(worktree, include_closed=False):
    return owed_here(Reader(worktree), FOLLOWUP, include_closed)


def matching(found, kind=None, scope=None, include_closed=False):
    return [
        item
        for item in found
        if (kind is None or item.get("kind") == kind)
        and (scope is None or item["orphaned"] or item.get("scope") == scope)
        and (include_closed or is_open(item))
    ]


def repo_items(reader, name):
    return reader.items(locate(reader.wt, name))


def read(reader, kind=None, scope=None, include_closed=False):
    hub = hub_store(reader.wt, reader.own)
    branch = gitutil.branch_of(hub.wt)
    views = (scope,) if scope else (NEW, branch, reader.own_branch)
    in_view = lambda item: include_closed or item["orphaned"] or item.get("scope") in views
    found = [item for item in reader.items(reader.own) if in_view(item)]
    if kind in (None, IDEA) and not same_store(hub, reader.own):
        found += scoped(reader, hub, IDEA, branch)
    if kind != FOLLOWUP:
        for other in config.load().repos:
            store = registry_store(other)
            if store and not same_store(store, reader.own):
                found += not_in(found, touching(reader.items(store), {reader.own.name}))
    return matching(found, kind, scope, include_closed)


def feature_stores(worktree):
    """The stores of this worktree's repository, of the hub's, and of each repository the workspace's rows name, this one's first."""
    own = own_store(worktree)
    rows = [store_of(path, name) for name, path in records.workspace_rows(worktree).items() if config.is_valid_name(name)]
    found = {}
    for store in [own, hub_store(worktree, own), *rows]:
        if store.dir:
            found.setdefault(os.path.realpath(store.dir), store)
    return list(found.values())


def known_ids(stores):
    return [canonical for store in stores for canonical in store_ids(store)]


def store_named(worktree, stores, name):
    return next((store for store in stores if store.name == name), None) or locate(worktree, name)


def refuse_other_kinds(text):
    parsed = ids.parse(text)
    if parsed and (parsed.home != ids.REPOSITORY or parsed.kind != ids.BL or parsed.parts):
        sys.exit(f"{text} is not a backlog id; a backlog id is <repo>::{ids.BL}-<number>")


def load(worktree, text):
    """The store and the item typed text names, read through ids.only against the backlog ids of the feature's stores."""
    refuse_other_kinds(text)
    stores = feature_stores(worktree)
    canonical = ids.only(text, known_ids(stores), ids.BL)
    store = store_named(worktree, stores, ids.parse(canonical).repo)
    path = item_path(store, canonical)
    if not os.path.exists(path):
        sys.exit(f"{canonical} not found in {store.dir}")
    item = read_item(path)
    problem = item_problem(store, item)
    if problem:
        sys.exit(problem)
    return store, item


def body_text(args):
    parts = [open(args.body, encoding="utf-8").read().strip()] if args.body else []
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
    os.makedirs(store.dir, exist_ok=True)
    meta.update(id=item_id(store, ids.new_number()), created=ids.created())
    path = item_path(store, meta["id"])
    try:
        file_descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        sys.exit(f"{path} already exists, so {meta['id']} was not filed; run the add again for a new number")
    with os.fdopen(file_descriptor, "w", encoding="utf-8") as f:
        f.write(records.render(meta, f"\n# {meta['id']}. {meta['title']}\n{body}", FIELDS))
    return meta["id"]


def matched_ref(store, key):
    if not key:
        return ""
    if not present(store, key, "HEAD"):
        sys.exit(f"{key} is not in {store.wt}'s HEAD; give --removes a literal key as it appears in the source, or file with --trigger only")
    return gitutil.git(store.wt, "rev-parse", "--short", "HEAD", check=True)


def add(worktree, args):
    check_add(args)
    own = own_store(worktree)
    scope = args.scope or gitutil.branch_of(records.hub(worktree))
    if not scope:
        sys.exit("the hub's HEAD is detached; give --scope <branch>|new")
    store = target_store(worktree, args, own, scope)
    source, finding = records.stored_ids(worktree, [args.src or DEFAULT_FROM, args.finding or ""])
    meta = {
        "kind": args.kind,
        "title": title_of(args),
        "status": OPEN_STATUS if args.kind == IDEA else OWED,
        "scope": scope,
        "repos": ", ".join(repo.strip() for repo in (args.repos or "").split(",") if repo.strip()),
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


def move(item, scope):
    item["scope"] = scope
    write_item(item)


def rescope(worktree, text, scope):
    _, item = load(worktree, text)
    move(item, scope)
    return item["id"]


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
    return path, (open(path, encoding="utf-8").read() if os.path.exists(path) else "")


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
    records.write_atomic(path, markdown_text.append_to_section(notes, PURPOSE, purpose_line(item)))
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
    records.write_atomic(path, kept)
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


def days_old(item):
    try:
        return (datetime.date.today() - datetime.date.fromisoformat(item.get("date", ""))).days
    except ValueError:
        return None


def configured_main(worktree):
    repo = config.by_common_dir(config.load(), gitutil.common_dir(worktree))
    return repo.main if repo else ""


def known_main(worktree):
    """The repository's main branch, from the config else origin, or "" when neither names one."""
    return configured_main(worktree) or gitutil.remote_main(worktree).removeprefix(REMOTE)


def on_main(worktree):
    branch = gitutil.branch_of(worktree)
    return bool(branch) and branch == known_main(worktree)


def main_of(store):
    main = known_main(store.wt)
    if not main:
        sys.exit(
            f"no remote main in {store.wt} (no origin/HEAD, origin/main, or origin/master); run git remote set-head origin --auto there, or register the repository with its main branch in {config.path()}"
        )
    return main


def remote_ref(main):
    return REMOTE + main


def is_word_char(char):
    return bool(re.fullmatch(f"[{WORD_CHARS}]", char))


def key_pattern(key):
    literal = "".join("\\" + char if char in ERE_SPECIAL else char for char in key)
    before = f"(^|[^{WORD_CHARS}])" if is_word_char(key[0]) else ""
    after = f"([^{WORD_CHARS}]|$)" if is_word_char(key[-1]) else ""
    return before + literal + after


def present(store, key, ref):
    args = ("grep", "-E", "-q", "-e", key_pattern(key), ref)
    result = gitutil.git_run(store.wt, *args)
    if result.returncode > 1:
        sys.exit(gitutil.git_failure(store.wt, args, result))
    return result.returncode == 0


def landed_on_main(store, ref, item):
    if gitutil.is_ancestor(store.wt, item["matched"], ref):
        return True
    fork_point = gitutil.merge_base(store.wt, item["matched"], ref)
    # matched is gone once gc prunes it (a deleted or rebased branch); a squash merge of the filed code still comes after filing.
    since_fork = (f"{fork_point}..{ref}",) if fork_point else (f"--since={filed_at(item)}", ref)
    pickaxe = ("--pickaxe-regex", f"-S{key_pattern(item['removes'])}")
    return bool(gitutil.git(store.wt, "log", "-1", "--format=%h", *pickaxe, *since_fork))


def filed_at(item):
    return datetime.datetime.fromisoformat(item["created"].replace("Z", "+00:00")).strftime("%Y-%m-%d %H:%M:%S +0000")


def fate(store, ref, item):
    if present(store, item["removes"], ref):
        return PRESENT
    return GONE if landed_on_main(store, ref, item) else NOT_LANDED


def checkable(item):
    return bool(item.get("removes") and item.get("matched"))


FATE_WORDS = {PRESENT: "still on main", GONE: "likely done", NOT_LANDED: "not landed yet"}


def fate_text(item, fates):
    """The words for a cleanup's code: its fate from fates (by item id) when the cleanup is checkable, else what it waits on."""
    if checkable(item):
        return FATE_WORDS[fates[item["id"]]]
    return f"waiting on {item['trigger']}" if item.get("trigger") else "not checkable"


def grep_line(store, ref, item):
    state = {PRESENT: f"still present on {ref}", GONE: f"gone from {ref}", NOT_LANDED: f"absent from {ref}, but its code has not landed on {ref}"}[
        fate(store, ref, item)
    ]
    progress = f" (in progress: {item['ref']})" if item.get("ref") else ""
    return f"{item['id']} {item.get('title', '')}: {item['removes']} {state}{progress}"


def age_text(item):
    age = days_old(item)
    return f"{age} day{'' if age == 1 else 's'} old" if age is not None else ""


def scope_text(item):
    if item["orphaned"]:
        return f"from {item['scope']}, branch gone"
    scope = item.get("scope") or "none"
    return "new work" if scope == NEW else scope


def trigger_line(item):
    age = age_text(item)
    aged = f", {age}" if age else ""
    unchecked = f", {item['removes']} not checkable" if item.get("removes") else ""
    return f"{item['id']} {item.get('title', '')}: trigger: {item.get('trigger') or 'none'}{aged}{unchecked}"


def fetch_line(store):
    fetched = records.last_fetch(gitutil.common_dir(store.wt))
    return f"last fetch: {fetched[0]} ({fetched[1]})" if fetched else "last fetch: none (no FETCH_HEAD)"


def owed_cleanups(reader, store):
    return [item for item in reader.items(store) if item.get("kind") == CLEANUP and is_open(item)]


def cleanup_fates(reader):
    """The remote main ref and each checkable owed cleanup with its fate there, as (item, fate) pairs."""
    greppable = [item for item in owed_cleanups(reader, reader.own) if checkable(item)]
    ref = remote_ref(main_of(reader.own)) if greppable else ""
    return ref, [(item, fate(reader.own, ref, item)) for item in greppable]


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
        sys.stdout.write(open(load(args.wt, args.iid)[1]["path"], encoding="utf-8").read())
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
