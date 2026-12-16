"""The backlog store (<git common dir>/clerk-dev/backlog/): its item format, reading and writing, and the lookups other scripts make on items."""

import datetime, os, re, sys
from typing import NamedTuple
from atomic_files import write_atomic
import config, gitutil, ids, markdown_text, paths, record_files, stores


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
BACKLOG = "the backlog"
REMOTE = "origin/"
WORD_CHARS = "A-Za-z0-9_"
ERE_SPECIAL = set("\\.[]()*+?{}|^$")


class Store(NamedTuple):
    name: str
    wt: str
    dir: str

    @property
    def item_files(self):
        return stores.ItemFiles(ids.BL, self.dir, BACKLOG, ids.REPOSITORY, self.name)


def backlog_dir(worktree):
    return os.path.join(paths.repo_dir(worktree), "backlog") if gitutil.common_dir(worktree) else ""


def store_of(worktree, name):
    return Store(name, os.path.abspath(worktree), backlog_dir(worktree))


def own_store(worktree):
    return store_of(worktree, config.repo_of(worktree).name)


def hub_store(worktree, own):
    hub_dir = record_files.hub(worktree)
    if gitutil.common_dir(hub_dir) == gitutil.common_dir(worktree):
        return own
    return own_store(hub_dir)


def registry_store(repo):
    store = store_of(repo.checkout, repo.name)
    return store if store.dir else None


def locate(worktree, name):
    _, repos = record_files.workspace(worktree)
    row = store_of(repos[name], name) if repos.get(name) else None
    if row and row.dir:
        return row
    known_in = f"the workspace manifest ({paths.workspace(worktree)}) or {config.path()}"
    return registry_store(config.registered_or_exit(name, known_in))


def same_store(left, right):
    return os.path.realpath(left.dir) == os.path.realpath(right.dir)


def owner(item):
    return ids.parse(item["id"]).repo


def prose(item, arg):
    return re.sub(r"\s+", " ", markdown_text.body_section(item.get("body", ""), dict(SECTIONS)[arg])).rstrip(".")


def kind_name(item):
    return NAMES.get(item.get("kind"), item.get("kind", ""))


def write_item(item):
    write_atomic(item["path"], markdown_text.render(item, item["body"], FIELDS))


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
        found, problems = stores.read(store.item_files)
        self.problems.update(dict.fromkeys(problems))
        for item in found:
            scope = item.get("scope", "")
            item["orphaned"] = bool(scope) and scope != NEW and not self.exists(store, scope)
        return found


def touched(item, names):
    return next((repo for repo in markdown_text.comma_list(item.get("repos")) if repo in names), None)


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
    rows = [store_of(path, name) for name, path in record_files.workspace_rows(worktree).items() if config.is_valid_name(name)]
    found = {}
    for store in [own, hub_store(worktree, own), *rows]:
        if store.dir:
            found.setdefault(os.path.realpath(store.dir), store)
    return list(found.values())


def known_ids(backlogs):
    return [canonical for store in backlogs for canonical in stores.file_ids(store.item_files)]


def store_named(worktree, backlogs, name):
    return next((store for store in backlogs if store.name == name), None) or locate(worktree, name)


def refuse_other_kinds(text):
    parsed = ids.parse(text)
    if parsed and (parsed.home != ids.REPOSITORY or parsed.kind != ids.BL or parsed.parts):
        sys.exit(f"{text} is not a backlog id; a backlog id is <repo>::{ids.BL}-<number>")


def load(worktree, text):
    """The store and the item typed text names, read through ids.only against the backlog ids of the feature's stores."""
    refuse_other_kinds(text)
    backlogs = feature_stores(worktree)
    canonical = ids.only(text, known_ids(backlogs), ids.BL)
    store = store_named(worktree, backlogs, ids.parse(canonical).repo)
    item, problem = stores.found(store.item_files, canonical)
    if problem:
        sys.exit(problem)
    return store, item


def move(item, scope):
    item["scope"] = scope
    write_item(item)


def rescope(worktree, text, scope):
    _, item = load(worktree, text)
    move(item, scope)
    return item["id"]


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


def age_text(item):
    age = days_old(item)
    return f"{age} day{'' if age == 1 else 's'} old" if age is not None else ""


def scope_text(item):
    if item["orphaned"]:
        return f"from {item['scope']}, branch gone"
    scope = item.get("scope") or "none"
    return "new work" if scope == NEW else scope


def owed_cleanups(reader, store):
    return [item for item in reader.items(store) if item.get("kind") == CLEANUP and is_open(item)]


def cleanup_fates(reader):
    """The remote main ref and each checkable owed cleanup with its fate there, as (item, fate) pairs."""
    greppable = [item for item in owed_cleanups(reader, reader.own) if checkable(item)]
    ref = remote_ref(main_of(reader.own)) if greppable else ""
    return ref, [(item, fate(reader.own, ref, item)) for item in greppable]


def fetch_line(store):
    fetched = gitutil.last_fetch(gitutil.common_dir(store.wt))
    return f"last fetch: {fetched[0]} ({fetched[1]})" if fetched else "last fetch: none (no FETCH_HEAD)"
