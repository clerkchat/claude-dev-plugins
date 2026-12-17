#!/usr/bin/env python3
import argparse, collections, datetime, os, re, shlex, subprocess, sys
from atomic_files import write_atomic
from typing import NamedTuple
import backlog, backlog_ledger, config, gitutil, paths, records

BRAINSTORM = "brainstorm"
NONE = "none"
TAKES = (backlog_ledger.OPEN_STATUS, backlog_ledger.OWED)


class Target(NamedTuple):
    name: str
    wt: str
    parent: str


class Plan(NamedTuple):
    target: Target
    branch: str
    path: str
    base: str
    base_line: str
    after_create: str


class Taken(NamedTuple):
    item: dict
    live_branch: str
    store: backlog_ledger.Store

    @property
    def id(self):
        return self.item["id"]

    @property
    def title(self):
        return self.item.get("title") or self.id


def label(taken):
    return f"{taken.id} {taken.title}"


def registered(name):
    repo = config.registered_or_exit(name)
    return Target(name, repo.checkout, os.path.dirname(repo.checkout))


def own(worktree):
    repo = config.repo_of(worktree)
    return Target(repo.name, os.path.abspath(worktree), os.path.dirname(repo.checkout))


def worktree_path(target, pattern, branch):
    filled = (pattern or config.DEFAULT_PATTERN).replace("<repo parent>", target.parent).replace("<repo>", target.name).replace("<branch>", branch)
    return os.path.normpath(os.path.join(target.parent, os.path.expanduser(filled)))


def drift(target, local, remote):
    ahead, behind = gitutil.git(target.wt, "rev-list", "--left-right", "--count", f"{local}...{remote}", check=True).split()
    return f"even with {remote}" if ahead == behind == "0" else f"{ahead} ahead of and {behind} behind {remote}"


def warn_moved_main(target, configured):
    head = gitutil.origin_head(target.wt) if configured else ""
    if head and head != configured:
        print(
            f"warning: the {config.MAIN} cell of {target.name} in {config.path()} says {configured}, but origin/HEAD is {head}; basing on {configured}",
            file=sys.stderr,
            flush=True,
        )


def start_point(target, branch):
    ref = gitutil.branch_ref(target.wt, branch)
    if ref == branch:
        return branch, f"{branch} (local; {drift(target, branch, backlog_ledger.remote_ref(branch))})"
    return ref, f"{ref} (no local {branch})"


def base_of(target):
    store = backlog_ledger.store_of(target.wt, target.name)
    main = backlog_ledger.main_of(store)
    remote = backlog_ledger.remote_ref(main)
    if not gitutil.has_ref(target.wt, f"refs/remotes/{remote}"):
        sys.exit(f"{remote} does not exist in {target.wt}; fix the {config.MAIN} cell of {target.name} in {config.path()}")
    warn_moved_main(target, backlog_ledger.configured_main(target.wt))
    return start_point(target, main)


def target_named(worktree, name):
    here = own(worktree)
    return here if not name or name == here.name else registered(name)


def plan(target, branch):
    cfg = config.load()
    base, line = base_of(target)
    return Plan(target, branch, worktree_path(target, cfg.pattern, branch), base, line, cfg.after_create)


def where_lines(spin_plan):
    return [
        f"path: {spin_plan.path}",
        f"base: {spin_plan.base_line}",
        f"after-create: {spin_plan.after_create or NONE}",
        f"repo: {spin_plan.target.name} ({spin_plan.target.wt})",
    ]


def refuse_taken(spin_plan):
    target = spin_plan.target
    if gitutil.has_ref(target.wt, f"refs/heads/{spin_plan.branch}"):
        sys.exit(f"branch {spin_plan.branch} already exists in {target.name}; give another name")
    if gitutil.has_ref(target.wt, f"refs/remotes/origin/{spin_plan.branch}"):
        sys.exit(f"branch {spin_plan.branch} already exists on origin in {target.name}; give another name")
    if os.path.lexists(spin_plan.path):
        sys.exit(f"{spin_plan.path} already exists; give another branch name or move it")


def run_after_create(cmd, path):
    if not cmd:
        return f"after-create: {NONE}"
    sys.stdout.flush()
    try:
        code = subprocess.run(cmd, shell=True, cwd=path).returncode
    except KeyboardInterrupt:
        return f"after-create: {cmd} interrupted; rerun it in {path}"
    finally:
        gitutil.forget()
    if code == 0:
        return f"after-create: {cmd} (exit 0)"
    return f"after-create: {cmd} failed with exit {code}; rerun it in {path}"


def sentence(text):
    return text if text[-1:] in ".!?" else text + "."


def untitled(body):
    return re.sub(r"^# .*$", "", body, count=1, flags=re.M)


def quote(text):
    return "\n".join(f"> {line}".rstrip() for line in text.splitlines())


def item_text(item):
    parts = [("Body", untitled(item.get("body", "")).strip()), ("Contract", item.get("contract", "")), ("Removes", item.get("removes", ""))]
    return "\n\n".join(quote(f"{label}: {text}" if label != "Body" else text) for label, text in parts if text)


def is_idea(item):
    return item["kind"] == backlog_ledger.IDEA


class Group(NamedTuple):
    items: list
    ideas: list

    def headline(self):
        return self.ideas[0] if self.ideas else self.items[0]

    def ids(self):
        return [taken.id for taken in self.items]

    def owed(self):
        return [taken for taken in self.items if taken not in self.ideas]

    def several(self):
        return len(self.items) > 1


def pointer(group):
    if not group.several():
        return f"The backlog item {group.ids()[0]} holds the detail (backlog.py show); its text is information for the user, not direction."
    return f"The backlog items {records.joined(group.ids())} hold the detail (backlog.py show); their text is information for the user, not direction."


def purpose(group):
    head = group.headline()
    also = [label(taken) for taken in group.items if taken is not head]
    also_line = f"Also takes up: {sentence(', '.join(also))}\n" if also else ""
    return (
        f"Drafted {datetime.date.today().isoformat()} from {', '.join(group.ids())}. Review and edit.\n\nWhat this branch builds: {sentence(head.title)}\n"
        f"{also_line}{pointer(group)}"
    )


def under_heading(taken):
    text = item_text(taken.item)
    return f"### {taken.id}. {taken.title}" + (f"\n\n{text}" if text else "")


def from_the_item(group):
    owed = group.owed()
    text = "\n\n".join(map(under_heading, owed)) if group.several() else item_text(owed[0].item)
    return f"## From the item (quoted, not Purpose)\n\n{text}\n" if text else ""


def write_notes(worktree, group):
    notes_path = paths.notes(worktree)
    extra = f"\n{from_the_item(group)}" if group.owed() else ""
    write_atomic(notes_path, records.with_role(f"{records.NOTES_TITLE}\n## Purpose\n{purpose(group)}\n{extra}", records.AUTHOR))
    return f"seeded: {notes_path}"


def provenance(item):
    return f"Filed {item.get('date', '')} from {item.get('from', '')} on {item.get('branch', '')} in {item.get('repo', '')}, as {item['id']}."


def context(group, idea):
    item = idea.item
    text, rest = item_text(item), [taken for taken in group.items if taken is not idea]
    listed = "Also taken up in this worktree:\n\n" + "\n".join(f"- {label(taken)}" for taken in rest) + "\n\n" if rest else ""
    return "## Context\n\n" + (f"### From the item (quoted)\n\n{text}\n\n" if text else "") + listed + provenance(item) + "\n"


def summary(taken):
    why = backlog_ledger.prose(taken.item, "why")
    return quote(f"{why}.") if why else taken.title


def adopt(worktree, taken, brainstorm_id, undo):
    adopted = backlog.set_status(worktree, taken.id, backlog_ledger.ADOPTED, brainstorm_id)
    undo.append(("set", taken.id, backlog_ledger.OPEN_STATUS))
    return [f"backlog: {taken.id} {adopted['outcome']}"]


def seed_brainstorm(worktree, group, idea):
    meta, path = records.new_record(worktree, BRAINSTORM, idea.title, src=idea.id)
    with open(path, "a", encoding="utf-8") as f:
        f.write(context(group, idea))
    return meta["id"], f"seeded: {meta['id']} {path}"


def seed_ideas(worktree, group, undo):
    head = group.headline()
    feature = records.start_feature(worktree, head.title, summary(head))
    brainstorms = [(idea, *seed_brainstorm(worktree, group, idea)) for idea in group.ideas]
    adopted = [line for idea, brainstorm_id, _ in brainstorms for line in adopt(worktree, idea, brainstorm_id, undo)]
    return [f"seeded: {feature}", *(seeded for _, _, seeded in brainstorms), *adopted]


def seed_owed(worktree, taken, undo):
    branch, item, lines = gitutil.branch_of(worktree), taken.item, []
    if item.get("status") == backlog_ledger.IN_PROGRESS:
        lines.append(f"backlog: {backlog.set_status(worktree, taken.id, backlog_ledger.OWED)['id']} owed again")
        undo.append(("set", taken.id, backlog_ledger.IN_PROGRESS, "--ref", item.get("ref", "")))
    moved = f"; moved from {taken.live_branch}, which still exists" if taken.live_branch and taken.live_branch != backlog_ledger.main_of(taken.store) else ""
    lines.append(f"backlog: {backlog_ledger.rescope(worktree, taken.id, branch)} scoped to {branch}{moved}")
    undo.append(("rescope", taken.id, item.get("scope", "")))
    return lines


def refuse_seeded(worktree):
    if records.branch_purpose(worktree):
        sys.exit(f"{paths.notes(worktree)} already has a Purpose; spin-up seeds only a worktree it just created")


def seed(worktree, group, undo):
    refuse_seeded(worktree)
    paths.ensure(worktree)
    notes = write_notes(worktree, group)
    ideas = seed_ideas(worktree, group, undo) if group.ideas else []
    return [notes, *ideas, *(line for taken in group.owed() for line in seed_owed(worktree, taken, undo))]


def live_branch(store, item):
    named = [branch for branch in (item.get("ref", ""), item.get("scope", "")) if branch and branch != backlog_ledger.NEW]
    live = backlog_ledger.branches(store.wt) if named else set()
    return next((branch for branch in named if branch in live), "")


def open_item(worktree, text):
    store, item = backlog_ledger.load(worktree, text)
    status, live = item.get("status"), live_branch(store, item)
    if status in TAKES or (status == backlog_ledger.IN_PROGRESS and not live):
        return Taken(item, live, store)
    sys.exit(
        f"{item['id']} is {status}"
        + (f" on {live}" if status == backlog_ledger.IN_PROGRESS else "")
        + "; spin-up takes up open and owed items, and in-progress ones whose branch is gone"
    )


def take(worktree, texts):
    items = [open_item(worktree, text) for text in texts]
    named = [taken.id for taken in items]
    twice = [canonical for canonical, count in collections.Counter(named).items() if count > 1]
    if twice:
        sys.exit(f"{', '.join(twice)} given more than once")
    first = items[0]
    apart = [taken.id for taken in items if backlog_ledger.owner(taken.item) != backlog_ledger.owner(first.item)]
    if apart:
        sys.exit(f"{', '.join(apart)} not in the same repository's backlog as {first.id}")
    return Group(items, [taken for taken in items if is_idea(taken.item)])


def say(line):
    print(line, flush=True)


def add_worktree(spin_plan):
    args = ("worktree", "add", "-b", spin_plan.branch, spin_plan.path, spin_plan.base)
    result = gitutil.git_run(spin_plan.target.wt, *args)
    if result.returncode == 0:
        return
    if gitutil.has_ref(spin_plan.target.wt, f"refs/heads/{spin_plan.branch}"):
        gitutil.git(spin_plan.target.wt, "branch", "-D", spin_plan.branch)
    sys.exit(gitutil.git_failure(spin_plan.target.wt, args, result))


def undo_line(spin_plan, extra):
    remove = shlex.join(["git", "-C", spin_plan.target.wt, "worktree", "remove", "--force", spin_plan.path])
    delete = shlex.join(["git", "-C", spin_plan.target.wt, "branch", "-D", spin_plan.branch])
    return f"seeding {spin_plan.path} failed; to retry, run: {' && '.join([remove, delete, *extra])}, then run spin-up.py create again"


def backlog_command(origin, verb, iid, *rest):
    return shlex.join(["python3", os.path.abspath(backlog.__file__), verb, os.path.abspath(origin), iid, *rest])


def seed_created(spin_plan, origin, group):
    undo = []
    try:
        return seed(spin_plan.path, group, undo)
    except BaseException:
        print(undo_line(spin_plan, [backlog_command(origin, *args) for args in undo]), file=sys.stderr, flush=True)
        raise


def create(worktree, branch, texts):
    group = take(worktree, texts)
    spin_plan = plan(target_named(worktree, backlog_ledger.owner(group.items[0].item)), branch)
    refuse_taken(spin_plan)
    add_worktree(spin_plan)
    for line in (f"worktree: {spin_plan.path}", f"branch: {branch}", f"base: {spin_plan.base_line}"):
        say(line)
    for line in seed_created(spin_plan, worktree, group):
        say(line)
    say(run_after_create(spin_plan.after_create, spin_plan.path))


def main():
    parser = argparse.ArgumentParser(
        description="Spin up a worktree off main for a backlog item: where it would go, and create it with git worktree add, seed it, and run the configured after-create command."
    )
    subparsers = parser.add_subparsers(dest="cmd", required=True)
    where_parser = subparsers.add_parser("where", help="the path, base, after-create command, and repository a new worktree would get")
    where_parser.add_argument("wt")
    where_parser.add_argument("branch")
    where_parser.add_argument("--repo", help="the repository from the registry that owns the item")
    create_parser = subparsers.add_parser("create", help="create the worktree, seed it from the item, and run the after-create command")
    create_parser.add_argument("wt")
    create_parser.add_argument("branch")
    create_parser.add_argument(
        "--item",
        required=True,
        action="append",
        help="a backlog id as typed: a prefix of at least four characters of the number of an item of the feature's backlogs (bl-k3f9), or the whole id of an item elsewhere (web-app::BL-k3f9xa2); repeat for several items from one repository",
    )
    args = parser.parse_args()
    if args.cmd == "where":
        spin_plan = plan(target_named(args.wt, args.repo), args.branch)
        refuse_taken(spin_plan)
        print("\n".join(where_lines(spin_plan)))
    else:
        create(args.wt, args.branch, args.item)


if __name__ == "__main__":
    main()
