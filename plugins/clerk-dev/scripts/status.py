#!/usr/bin/env python3
"""Where a worktree's review work stands, from files and git only.

Usage: status.py [WORKTREE] [--run LABEL] [--no-mark] [--focus all|design|implementation|review|blockers] [--area NAME|BRIEF-4tn8]
       status.py [WORKTREE] --setup
       status.py [WORKTREE] --map

Every view but --setup starts with the feature's lifecycle strip (lifecycle.py)
as its first line, when the worktree has a feature. Every id it prints is in its
short form among the feature's ids (BUILD-9bz3, BRIEF-4tn8.CHECK-1.Q-6), and an
id outside the feature is printed whole (web:feat/y:BUILD-9bz3e1w); when the
feature's ids cannot be gathered, as under --setup with no config row, every id
is printed whole. A list of ids puts each on its own line with its title, and a
list of more than 12 is cut after 12 with a count of the rest.

--focus design prints whether the feature is ready to build: readiness per
piece of the overview's plan (brief, design check, settle-first questions,
Baseline, how far built), each area's decisions and design, open questions by
area (flagging checks of superseded records), and the overview's gaps and
disagreements. --area prints one area, or one brief (a piece) and its area:
the overview's summary of it, its records, open questions, the disagreements
that name its records, build progress and passes on its briefs. Its text is an
area's name, or else one of the hub's records typed as any id is (brief-4tn8).

--focus implementation prints only the building: progress per brief here and in
the worktrees building the same feature, commits not in the build log, passes
in progress, the design questions and open items of the briefs being built, and
next steps about building. --focus review leaves out the feature and the build.

Prints a short Markdown summary:
  - the review run (its report, target, reviewed commit, date), and the feature
    run's report when one is linked;
  - commits since the review that no review has read: not a follow-up's
    commit, not the fix of a finding (status.tsv, commits.tsv, or a
    resolution note names it), not covered by a narrow review, not
    formatting only, not a merge; plus staged and unstaged changes; and a
    step suggesting a subsumption review once the fix commits since the
    reviewed head, or since the last such review the build log records, grow
    tests far faster than code (build.py fix_growth_step);
  - this worktree's open follow-ups, marking the ones created since the last
    status (the ledger's status-seen-backlog holds one line per backlog,
    `api 2026-12-02T09:15:00.000Z`, the time that status began reading it);
  - this worktree's open cleanups scoped to the branch, after the follow-ups,
    as "Cleanups owed here": one line each with id, title, and trigger (a
    cleanup whose code is gone from main appears only in the mark-done chore);
  - open follow-ups in the other worktrees of the workspace manifest;
  - findings: unmarked ones by report section, the unmarked ones added
    since the first report (tagged [new] in the report), the fix queue, discussions,
    the post queue (marked Post, not yet posted or changed since posting),
    in-progress fixes, and open findings whose code moved since the review;
  - implementation progress from the build log (build.py): per
    brief, requirements done, partial, in progress, and not started; handoffs
    stopped on a question or not landed; handoffs built since the last review;
    and the other worktrees' progress;
  - this worktree's passes (passes.py): open, ended but unchecked,
    and checked ones whose check run still has open findings;
  - the feature, when the hub (records.py hub) holds one: records by type,
    open design questions (settle-first ones named), open items in active
    briefs, and passes in progress in the other worktrees, by repository;
  - a numbered list of next steps, most pressing first; once triage is done
    and fixes have landed, the last step is the final pass.
    Follow-ups and cleanups owed here are steps with or without a review run.
    While the branch's own work has not started (no build log entry, no pass
    log entry, no review run, and either follow-ups or cleanups owed here or
    no commits past main), the list opens with the most specific start (open
    brainstorms, settle-first design questions, the first brief no build log
    names, the follow-ups and cleanups owed here, else the worktrees the
    building happens in, else the Purpose, or on the main branch picking a
    backlog item to spin up a worktree for), the Purpose line (none on the
    main branch) replaces the review line, no review is suggested, and the backlog chores
    (rescope an orphan, mark a gone cleanup done, take up a follow-up) come
    last, each beginning "Optional: ".

  - the setup gaps first, under Setup, when there are any (see --setup);
  - open deferred items (deferred.py) after the follow-ups: the
    count, and each item's id, text, and Revisit;
  - the Note of each open pass and open handoff, the next-step note a
    checkpoint left, under Next-step notes.
  - Rerouted, when a record of the feature or a branch or repository rule has
    a note starting `rerouted:` (an answer recorded in the wrong place): the
    count, and which.

--setup prints only what a feature work session is missing, one line each with
what to do, or "Setup: complete.": a clerk-dev config with a row for this
worktree's repository (without one, the checks that need its name are left
out, and every other view exits with that line); a Purpose and a Role line in
the branch notes, except on the main branch, which has none; a hub and feature when the worktree has a build log or passes, or another
worktree names it in its workspace and holds feature records; a review
workspace when records, briefs, or follow-ups name other repositories (or it
lacks a row for one, unless the branch notes have a Base line); workspace rows whose worktree is missing, or whose Repo
cell is not the config Name of its worktree; a plan with a done line on
every step when active briefs exist; a milestone under way whose Plan step is
gone or whose plan was superseded or discarded. It changes nothing.

--focus blockers prints the short list of what blocks the work: handoffs stopped
on a question, settle-first design questions, open follow-ups here, and open
findings in the review's "Fix before merging" section, whatever their mark,
then the next steps for each. It does not record which follow-ups it showed.

--map prints only where the work sits across the feature: a header naming the
feature, the repository, and the branch; the active plan's steps for this
repository, or the pieces when no plan is active, each done [x], current [>]
with what is happening on it, or not started [ ]; one line per other worktree
of the feature with its progress; and the counts of follow-ups owed here and
the feature's parked ideas. It prints nothing when there are no steps or pieces
here and no other worktrees. The default view shows the same map first.

--no-mark does not record which follow-ups it showed.
"""

import argparse, os, re, sys
from atomic_files import read_text, write_atomic
from typing import NamedTuple
from loading import load_script
from markdown_text import body_section, parse, plural, plural_s, section, table, table_rows
from record_files import DESIGN_CHECK, OPEN_ITEMS, started, workspace_rows
from records import brief_open_items, open_checks, open_questions, settle_refs
from gitutil import branch_of, branch_or_head, git, is_ancestor, worktrees
from ledgers import BuildLog, builder_logs, read_build, read_passes, related_worktrees
import backlog_ledger, branch_notes, build, config, guidance, ids, items, lifecycle, pass_ledger, paths, record_files, records, stores
import run_files as rf

stale_findings_script = load_script("stale-findings.py")

SECTION_NAMES = dict(zip(rf.TRIAGE_SECTIONS, ("Fix before merging", "Worth a look", "Already on main", "Cleanup and refactoring"), strict=True))
PURPOSE_START = "start the work the Purpose describes; ask for it, and it goes through building."
DRAFT_PR_STEP = 'Draft the pull request description: "draft the PR description" writes one per repository for you to post.'


def emit(worktree, text, strip=""):
    text = "\n".join(part for part in (strip, text) if part)
    if not text:
        return
    try:
        text = records.displayed(worktree, text)
    except SystemExit:
        pass
    print(text)


def short(text, limit=90):
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def origin_parts(item):
    """A follow-up's origin, "<repo> <sha>", as (repo, sha), the sha "" when the second word is not a commit."""
    origin = item.get("origin", "")
    words = origin.split()
    sha = words[1] if len(words) > 1 and rf.COMMIT_TOKEN.fullmatch(words[1]) else ""
    return re.split(r"[ @]", origin)[0], sha


def same_path(path, other):
    return os.path.realpath(path) == os.path.realpath(other)


class Here(NamedTuple):
    worktree: str
    rows: dict
    own_repo: str
    name_problem: str
    hub_dir: str | None
    hub_error: str | None
    hub_problem: str
    featured: bool
    recs: list
    on_main: bool


def here_of(worktree):
    own, name_problem = config.repo_or_problem(worktree)
    try:
        hub_dir, hub_error = record_files.hub(worktree), None
    except SystemExit as e:
        hub_dir, hub_error = None, str(e)
    hub_problem = "" if name_problem or not hub_dir or same_path(hub_dir, worktree) else config.repo_or_problem(hub_dir)[1]
    featured = bool(hub_dir) and started(hub_dir)
    recs = record_files.records(hub_dir) if featured else []
    on_main = backlog_ledger.on_main(worktree)
    return Here(worktree, workspace_rows(worktree), own.name if own else "", name_problem, hub_dir, hub_error, hub_problem, featured, recs, on_main)


def hub_feature_elsewhere(worktree, rows):
    """A worktree holding feature records that names this one in its review
    workspace, or that this one's workspace names: the hub it should point at."""
    real = os.path.realpath(worktree)
    near = [linked.path for linked in worktrees(worktree)]
    mine = set(rows.values())
    for path in dict.fromkeys([*rows.values(), *near]):
        if path != real and os.path.isdir(path) and started(path) and (path in mine or real in workspace_rows(path).values()):
            return path


def other_repos(here):
    """Repositories other than this one that its active records name, and the
    source repositories of its open follow-ups whose origin is a commit there."""
    named = {record.get("repo") for record in here.recs if record.get("type") != "brainstorm" and record.get("status") == "active"}
    named |= {repo for repo, sha in map(origin_parts, backlog_ledger.owed_followups(here.worktree)) if sha}
    return sorted(name for name in named if name and name != here.own_repo)


def plan_gaps(recs):
    if not any(record.get("type") == "brief" and record.get("status") == "active" for record in recs):
        return []
    plans = [record for record in recs if record.get("type") == "plan" and record.get("status") == "active"]
    if not plans:
        return ["no active plan: propose the milestones to the user and record them as a plan (the feature skill)"]
    out = []
    for record in plans:
        steps = record_files.plan_steps(record)
        if not steps:
            out.append(f"plan {record['id']} has no numbered steps: add the milestones in a new plan superseding it (the feature skill)")
            continue
        bare = [str(number) for number, text in steps.items() if not re.search(r"\bdone\b", text, re.I)]
        if bare:
            out.append(
                f"plan {record['id']} has no done line on step{plural_s(bare)} {', '.join(bare)}: supersede it with a plan that gives each step one (the feature skill)"
            )
    return out


def milestone_drift(worktree, hub_dir, entries):
    out = []
    try:
        for milestone in build.milestones(entries):
            ref = milestone["f"].get("Plan")
            if not ref or milestone["f"].get("Status") == "abandoned" or build.milestone_view(worktree, milestone).ready:
                continue
            record, text = record_files.plan_step(hub_dir, ref)
            who, fix = (
                f"{milestone['id']} points at plan step {ref}",
                "; point its Plan line in the build log at the current plan's step, or abandon it (build.py abandon)",
            )
            if not record:
                out.append(f"{who}, but no plan has that id{fix}")
            elif record.get("status") != "active":
                out.append(
                    f"{who}, but {record['id']} is {record.get('status')}" + (f" by {record['superseded_by']}" if record.get("superseded_by") else "") + fix
                )
            elif text is None:
                out.append(f"{who}, but {record['id']} has no such step{fix}")
    except SystemExit:
        pass
    return out


def purpose_gaps(here, notes):
    purpose = branch_notes.purpose_of(notes)
    return (
        []
        if purpose or here.on_main
        else [
            "Purpose: "
            + ("the branch notes have no Purpose" if purpose is not None else "no .clerk-dev/branch-notes.md")
            + "; draft it as tracking.md's Branch notes describes and show it to the user"
        ]
    )


def role_gaps(here, notes):
    if notes is None or here.on_main:
        return []
    stated = branch_notes.stated_role(notes)
    if stated and stated.value in branch_notes.ROLES:
        return []
    problem = "the branch notes have no Role line" if stated is None else branch_notes.role_problem(stated)
    return [
        f"Role: {problem}; infer it as tracking.md's Branch notes describes and set it with records.py role <worktree> --set {'|'.join(branch_notes.ROLES)}"
    ]


def leftover_guidance_gaps(here, notes):
    problem = branch_notes.leftover_guidance(here.worktree, notes)
    return [problem] if problem else []


def notes_gaps(here):
    notes = branch_notes.read_branch_notes(here.worktree)
    return purpose_gaps(here, notes) + role_gaps(here, notes) + leftover_guidance_gaps(here, notes)


def manifest_name(worktree):
    return f"the workspace manifest ({os.path.relpath(paths.workspace(worktree), worktree)})"


def row_gap(name, path, manifest):
    if not os.path.isdir(path):
        return f"workspace row {name}: {path} does not exist; fix the row in {manifest} or create the worktree"
    if config.missing_problem():
        return None
    repo, problem = config.repo_or_problem(path)
    if problem:
        return f"workspace row {name}: {problem}; fix the row in {manifest} or the config"
    if repo.name != name:
        return f"workspace row {name}: {path} is {repo.name} in {config.path()}; change the Repo cell to {repo.name} in {manifest}"
    return None


def reported_elsewhere(here, path):
    return bool((here.name_problem and same_path(path, here.worktree)) or (here.hub_problem and same_path(path, here.hub_dir)))


def workspace_gaps(here):
    manifest = manifest_name(here.worktree)
    rows = [(name, path) for name, path in here.rows.items() if not reported_elsewhere(here, path)]
    gaps = [gap for name, path in rows if (gap := row_gap(name, path, manifest))]
    declared, _ = record_files.workspace(here.worktree)
    if declared and os.path.realpath(os.path.expanduser(declared)) not in here.rows.values() and not os.path.isdir(os.path.expanduser(declared)):
        gaps.append(f"hub {declared} (the Hub line of {manifest}) does not exist; fix the line")
    return gaps


def feature_gaps(here, built):
    if not here.hub_dir or here.featured:
        return []
    elsewhere = hub_feature_elsewhere(here.worktree, here.rows)
    if elsewhere:
        return [
            f"feature records are in {elsewhere} but this worktree has no hub; add a `Hub:` line to {manifest_name(here.worktree)} (skills/review/workspace-manifest.md)"
        ]
    pass_entries, _ = read_passes(here.worktree)
    return (
        [
            "this worktree has a "
            + ("build log" if built else "pass log")
            + ' but no feature; start one: records.py start <worktree> "<name>" (the feature skill)'
        ]
        if built or pass_entries
        else []
    )


def hub_is_elsewhere(here):
    return bool(here.hub_dir) and not same_path(here.hub_dir, here.worktree)


def coverage_gaps(here):
    named = other_repos(here)
    if not named:
        return []
    if not here.rows:
        return [f"records or follow-ups name {', '.join(named)} but there is no review workspace; set one up as skills/review/workspace-manifest.md describes"]
    missing = sorted(set(named) - set(here.rows))
    # A stacked worktree's workspace file names only its hub and itself; the hub's file holds the other repositories.
    if not missing or (branch_notes.stated_base(branch_notes.read_branch_notes(here.worktree)) and hub_is_elsewhere(here)):
        return []
    return [
        f"records or follow-ups name {', '.join(missing)} but the review workspace has no row for {them(missing)}; add {'one' if len(missing) == 1 else 'rows'}"
    ]


def plan_progress_gaps(here, built):
    return plan_gaps(here.recs) + milestone_drift(here.worktree, here.hub_dir, built) if here.featured else []


def name_gaps(here):
    return [problem for problem in (here.name_problem, here.hub_problem) if problem]


def store_gaps(here):
    return stores.read(backlog_ledger.store_of(here.worktree, here.own_repo).item_files).problems if here.own_repo else []


def setup_gaps(here, built):
    """What a feature work session in this worktree is missing, one line each
    with what to do. Reads only; never writes."""
    named = coverage_gaps(here) if here.own_repo else []
    return name_gaps(here) + notes_gaps(here) + workspace_gaps(here) + feature_gaps(here, built) + named + plan_progress_gaps(here, built) + store_gaps(here)


def setup_lines(gaps):
    return ["**Setup:**"] + [f"- {gap}" for gap in gaps] + [""] if gaps else []


def next_step_lines(pass_entries, entries):
    live = [entry for entry in pass_entries if entry["f"].get("Status") == "open"] + [entry for entry in entries if entry["f"].get("Status") in build.OPEN]
    notes = [f"- {entry['id']} {entry['title']}: {entry['f']['Note']}" for entry in live if entry["f"].get("Note")]
    return ["", "**Next-step notes:**"] + notes if notes else []


def deferred_lines(worktree):
    deferred = items.not_done(items.read(paths.deferred(worktree)))
    return (
        [f"**Deferred items:** {len(deferred)} open."]
        + [
            f"- {item['id']}: {short(item['text'])}" + (f" (revisit: {item['fields']['Revisit']})" if item["fields"].get("Revisit") else "")
            for item in deferred
        ]
        if deferred
        else []
    )


REROUTED_RE = re.compile(r"^\s*(?:[-*]\s+)?(?:\d{4}-\d{2}-\d{2}\.?\s+)?rerouted:", re.I)


def rerouted_lines(here):
    rerouted = [
        record["id"]
        for record in here.recs + record_files.branch_and_repository_rules(here.worktree)
        if REROUTED_RE.match(record.get("note", "")) or any(REROUTED_RE.match(line) for line in parse(record["path"])[1].splitlines())
    ]
    if not rerouted:
        return []
    return ["", f"**Rerouted:** {len(rerouted)}:", *id_lines(rerouted, "")]


def pass_word(entry):
    """A pass's state in a few words: open, ended, or its check's result."""
    fields = entry["f"]
    status = fields.get("Status", "")
    if status == "ended":
        return "ended, not checked" + (" (no commits)" if fields.get("Note") == "no commits" else "")
    if status != "checked":
        return status
    check = fields.get("Check") or ""
    check_counts = pass_ledger.counts(check)
    if check_counts is None:
        return "checked, " + check.split(";")[-1].strip()
    total = sum(check_counts.values())
    return "checked, clean" if total == 0 else f"checked, {plural(total, 'finding')} in `{pass_ledger.check_label(entry)}`"


def pass_line(entry):
    return f"{entry['id']} {entry['title']} {pass_word(entry)}"


def seen_lines(worktree):
    return [line for line in rf.read_text(paths.seen_backlog(worktree)).splitlines() if line.strip()]


def read_seen(worktree):
    """{store name: its seen mark}; a line whose time is not in the form ids.created writes is no mark."""
    pairs = [line.split() for line in seen_lines(worktree)]
    return {pair[0]: pair[1] for pair in pairs if len(pair) == 2 and ids.is_created(pair[1])}


def write_seen(worktree, store_name, seen_at):
    kept = [line for line in seen_lines(worktree) if line.split()[0] != store_name]
    try:
        write_atomic(paths.seen_backlog(worktree), "".join(f"{line}\n" for line in [*kept, f"{store_name} {seen_at}"]), mode=0o666)
    except OSError:
        pass


def seen_mark_and_items(reader, marking):
    # Taken before the store is read, so an item filed during the read is new next time rather than hidden for good.
    seen_at = ids.created() if marking else None
    return seen_at, reader.items(reader.own)


def is_new(item, seen):
    store_name = backlog_ledger.owner(item)
    return store_name in seen and record_files.made_after(item, seen[store_name])


DETACHED_NOTE = "HEAD is detached; follow-ups owed here not shown."


def detached(worktree):
    return not branch_of(worktree)


def followups_step(open_items):
    return f'Work the open follow-up{plural_s(open_items)} ({len(open_items)}): "go through the follow-ups".'


def owed_steps(own_work):
    followups, cleanups = own_work.followups, own_work.cleanups
    steps = []
    if followups:
        steps.append(with_item_ids(followups_step(followups), followups))
    if cleanups:
        steps.append(
            with_item_ids(
                f"Work the open cleanup{plural_s(cleanups)} owed here ({len(cleanups)}): ask for {'it' if len(cleanups) == 1 else 'each'} by id, and it goes through building.",
                cleanups,
            )
        )
    return steps


def followup_lines(open_items, seen):
    new = [item for item in open_items if is_new(item, seen)]
    lines = [f"**Follow-ups owed here:** {len(open_items)} open" + (f", {len(new)} new since the last status" if new else "") + "."]
    for item in open_items:
        tag = " (new)" if is_new(item, seen) else ""
        lines.append(f"- {item['id']}: {short(item.get('title', ''))} ({item.get('origin') or 'source unknown'}){tag}")
    return lines


def item_line(item, *notes):
    return f"{item['id']}: {short(item.get('title', ''), 80)} ({', '.join([backlog_ledger.kind_name(item), *notes])})"


def owed_cleanup_lines(cleanups):
    if not cleanups:
        return []
    return [f"**Cleanups owed here:** {len(cleanups)} open."] + [f"- {item_line(item, 'trigger: ' + (item.get('trigger') or 'none'))}" for item in cleanups]


def them(subjects):
    return "it" if len(subjects) == 1 else "them"


def kind_counts(backlog_items):
    counts = [(backlog_ledger.NAMES[kind], sum(1 for item in backlog_items if item.get("kind") == kind)) for kind in backlog_ledger.KINDS]
    return ", ".join(plural(count, name) for name, count in counts if count)


def gone_line(item, ref):
    return f"- gone: {item_line(item, item['removes'] + ' is gone from ' + ref)}"


class GoneCheck(NamedTuple):
    ref: str
    gone: list
    fates: dict
    problem: str


def gone_check(reader):
    try:
        ref, checked = backlog_ledger.cleanup_fates(reader)
    except SystemExit as e:
        return GoneCheck("", [], {}, str(e))
    gone = [item for item, fate in checked if fate == backlog_ledger.GONE]
    return GoneCheck(ref, gone, {item["id"]: fate for item, fate in checked}, "")


def gone_lines(check):
    return [gone_line(item, check.ref) for item in check.gone]


def cleanup_lines(reader, check):
    if check.problem:
        return [f"- cleanups not checked: {check.problem}"], []
    gone = check.gone
    if not gone:
        return [], []
    return [f"- {backlog_ledger.fetch_line(reader.own)}"], [
        with_item_ids(f"Mark the cleanup{plural_s(gone)} done: {'its' if len(gone) == 1 else 'their'} code is gone from {check.ref}.", gone)
    ]


def since_label(item):
    return "since " + (item.get("date") or "an unknown date")


def oldest_lines(open_items):
    return [f"- oldest: {item_line(item, since_label(item))}" for item in open_items[:3]]


TABLE_KINDS = (backlog_ledger.IDEA, backlog_ledger.FOLLOWUP, backlog_ledger.CLEANUP)
ITEM_TABLE_HEAD = ["Item", "What it is", "Scope", "Age"]


def item_row(item):
    return [item["id"], item.get("title", ""), backlog_ledger.scope_text(item), backlog_ledger.age_text(item) or "unknown"]


def item_table(items):
    return table(ITEM_TABLE_HEAD, [item_row(item) for item in items])


def cleanup_status(check, item):
    return "not checked" if check.problem else backlog_ledger.fate_text(item, check.fates)


def cleanup_table(items, check):
    """Cleanups whose code is gone come first, since those are the ones to mark done."""
    ordered = sorted(items, key=lambda item: item not in check.gone)
    return table([*ITEM_TABLE_HEAD, "Status"], [[*item_row(item), cleanup_status(check, item)] for item in ordered])


def kind_table(kind, items, check):
    body = cleanup_table(items, check) if kind == backlog_ledger.CLEANUP else item_table(items)
    return [f"{backlog_ledger.NAMES[kind].capitalize()}s:", "", *body]


def kind_table_lines(open_items, check):
    blocks = [kind_table(kind, items, check) for kind in TABLE_KINDS if (items := [item for item in open_items if item.get("kind") == kind])]
    lines = []
    for block in blocks:
        lines += [*([""] if lines else []), *block]
    return lines


def orphan_lines(orphans):
    return [f"- orphaned: {item_line(item, backlog_ledger.scope_text(item))}" for item in orphans]


def unowned(item):
    return item.get("scope") == backlog_ledger.NEW or item["orphaned"]


def spin_up_step(open_items, main):
    if not open_items:
        return "the backlog is empty; spin up a worktree for new work with the spin-up skill."
    free = [item for item in open_items if unowned(item) or item.get("scope") == main]
    example = f': "spin up {free[0]["id"]}"' if free else ""
    return f"pick a backlog item and spin up a worktree for it with the spin-up skill{example}."


def takeable(backlog_items):
    return [item for item in backlog_items if item.get("kind") == backlog_ledger.FOLLOWUP and unowned(item)]


def optional(chores):
    return [f"Optional: {chore}" for chore in chores]


def backlog_section(here, reader, open_items, check, out):
    if not open_items:
        return []
    lines = [f"**Backlog:** {len(open_items)} open ({kind_counts(open_items)})."]
    orphans = [item for item in open_items if item["orphaned"]]
    lines += kind_table_lines(open_items, check) if here.on_main else oldest_lines(open_items) + orphan_lines(orphans) + gone_lines(check)
    steps = [with_item_ids(f"Rescope the orphaned item{plural_s(orphans)} to new work, or drop {them(orphans)} with a reason.", orphans)] if orphans else []
    clines, csteps = cleanup_lines(reader, check)
    lines += clines
    steps += csteps
    branch = branch_of(here.worktree)
    takeable_items = takeable(open_items) if branch and not here.on_main else []
    lines += [f"- could take up here: {item_line(item, backlog_ledger.scope_text(item), item.get('origin') or 'source unknown')}" for item in takeable_items]
    if takeable_items:
        steps.append(
            with_item_ids(
                f"Take up the follow-up{plural_s(takeable_items)} on this branch by rescoping {them(takeable_items)} to {branch}, or leave {them(takeable_items)} for later.",
                takeable_items,
            )
        )
    out += [""] + lines
    return steps


LISTED_IDS = 12


def id_lines(found, indent="  "):
    """One list item per id, which records.displayed follows with the id's name,
    cut after LISTED_IDS with a count of the rest."""
    lines = [f"{indent}- {found_id}" for found_id in found[:LISTED_IDS]]
    return lines + ([f"{indent}- and {len(found) - LISTED_IDS} more"] if len(found) > LISTED_IDS else [])


def open_in_check(head, check, settle_first_questions):
    """A check's open-questions line, with its settle-first questions one per line under it."""
    if not settle_first_questions:
        return [head]
    return [f"{head}, settle-first:", *id_lines(settle_refs(check, settle_first_questions))]


def with_ids(text, found):
    """A next step and the ids it is about, one per line under it; next_lines
    indents them under the step's number."""
    return "\n".join([text, *id_lines(found, "")])


def with_item_ids(text, items):
    return with_ids(text, record_files.ids_of(items))


def as_bullets(lines, suffix=""):
    return [f"- {line.strip()}{suffix}" if not line.startswith(" ") else f"  - {line.strip()}" for line in lines]


def progress_list(rows):
    return as_bullets(build.progress_lines(rows))


def relink_lines(worktree, log):
    lines, steps = [], []
    count = len(log.relinked)
    if count:
        lines += [f"- Build log: {plural(count, 'entry', form='entries')} re-pointed after a rebase:", *id_lines(log.relinked)]
    for entry in log.unlinked:
        lines.append(f"- Build log: {entry['id']} unlinked, its commit {entry['f']['Commit']} is not on the branch: {build.unlinked_reason(entry)}")
        steps.append(f'Re-link {entry["id"]} ({entry["title"]}) by hand to the commit that built it: "re-link {entry["id"]} to <sha>".')
    if build.landed(worktree, log.entries):
        lines.append("- Build log: the branch is merged; its log is history and is no longer re-pointed.")
    return lines, steps


def is_design_check(check):
    return check["kind"] == DESIGN_CHECK


def stopped_question(entry, default=""):
    return entry["multi"]["Question"][-1] if entry["multi"]["Question"] else default


class BuilderProgress(NamedTuple):
    log: BuildLog
    rows: list | None


def progress_rows(log):
    """The log's progress rows, None when the log cannot be read."""
    if log.err:
        return None
    if not log.entries:
        return []
    try:
        return build.progress(log.path, log.entries)
    except SystemExit:
        return None


def builders_progress(theirs):
    return [BuilderProgress(log, progress_rows(log)) for log in theirs]


def briefs_elsewhere(progress):
    return {builder.log.path: {row.spec for row in builder.rows} for builder in progress if builder.rows is not None and builder.log.entries}


def build_block(worktree, out, unreviewed, mine, progress, render=progress_list):
    first, later = [], []
    others = []
    for builder in progress:
        if builder.rows is None:
            others.append(f"{builder.log.name}: build log unreadable")
            continue
        others += [f"{builder.log.name}: {line.strip()}" for line in build.progress_lines(builder.rows) if not line.startswith(" ")]
    entries, err = mine.entries, mine.err
    rows, lines = [], []
    if entries and not err:
        try:
            rows = build.progress(worktree, entries)
            lines = render(rows)
        except SystemExit as e:
            err = str(e)
    if err:
        out.append("")
        out.append(f"**Implementation:** the build log could not be read: {err}")
        return first, later
    if not entries and not others:
        return first, later
    out.append("")
    out.append("**Implementation:**" + ("" if entries else " nothing built in this worktree yet."))
    out += lines
    rlines, rsteps = relink_lines(worktree, mine) if entries else ([], [])
    out += rlines
    out += [f"- {other}" for other in others]
    mlines, msteps = build.milestone_lines(worktree, entries) if entries else ([], [])
    if mlines:
        out += ["", "**Milestones:**"] + as_bullets(mlines)
        first += msteps
    for entry in entries:
        status = entry["f"].get("Status")
        if status == "stopped":
            question = stopped_question(entry, "its question")
            first.append(f"Answer {entry['id']} ({entry['title']})'s question, record the answer, then resend it: {question}")
        elif status == "handed-off":
            first.append(f"Land {entry['id']} ({entry['title']}): handed off and not committed; finish it, resend it, or abandon it.")
    first += rsteps
    built = [entry for entry in entries if entry["f"].get("Status") == "done" and any(build.names_commit(entry, sha) for sha, _ in unreviewed)]
    if built:
        later.insert(0, with_item_ids(f'Check the {plural(built, "handoff")} built since the last review: a pass review, or "re-review the branch".', built))
    for row in rows:
        spec, partial, left = row.spec, row.partial, row.not_started
        if partial:
            later.append(f"Finish the partial requirement{plural_s(partial)} of {spec}: {build.compress(spec, partial)}.")
        if left and not row.busy:
            next_step = "; ".join(f"{ids.part(spec, number)} {short(row.items[number], 70).rstrip('.')}" for number in left[:3])
            later.append(
                f"Next handoff for {spec}, from what is not started ({plural(left, 'requirement')}; the plan and the brief's order decide): {next_step}."
            )
    return first, later


def unsettled_brainstorms(recs):
    cited = {cited_id for record in recs for cited_id in ids.mentions(record.get("from", ""), ids.STORM)}
    return [record for record in recs if record.get("type") == "brainstorm" and record["id"] not in cited]


def feature_block(here, out, not_started):
    first, later = [], []
    if here.hub_error:
        out.append(f"**Feature:** {here.hub_error}")
        return first, later
    if not here.featured:
        return first, later
    worktree, hub_dir = here.worktree, here.hub_dir
    name = record_files.feature_name(hub_dir) or "feature"
    recs = here.recs
    active = {}
    for record in recs:
        if record.get("type") != "brainstorm" and record.get("status") == "active":
            active[record["type"]] = active.get(record["type"], 0) + 1
    order = ("design", "decision", "pieces", "plan", "brief")
    where = "" if os.path.realpath(hub_dir) == os.path.realpath(worktree) else f", records in {hub_dir}"
    out.append("")
    open_storms = unsettled_brainstorms(recs)
    counts = [plural(active[kind], f"active {kind}", form=f"active {kind}" if kind == "pieces" else None) for kind in order if kind in active] or [
        "none active"
    ]
    if open_storms:
        counts.append(plural(open_storms, "open brainstorm"))
    out.append(f"**Feature:** {name}: {plural(recs, 'record')} ({', '.join(counts)}){where}.")
    settle, open_q = [], 0
    for check, questions, settle_first_questions in open_checks(hub_dir):
        if is_design_check(check):
            open_q += len(questions)
        area = next((record.get("area") for record in recs if check["records"] and record["id"] == check["records"][0] and record.get("area")), "")
        out += open_in_check(
            f"- {OPEN_ITEMS[check['kind']]} open in {check['name']}{' (' + area + ')' if area else ''}: {len(questions)}", check, settle_first_questions
        )
        settle += settle_refs(check, settle_first_questions)
    for record in recs:
        if record.get("type") == "brief" and record.get("status") == "active":
            body = read_text(record["path"])
            open_count = len(brief_open_items(body))
            if open_count:
                out.append(
                    f"- {record['id']} {short(record.get('title', ''), 50)}{' (' + record['area'] + ')' if record.get('area') else ''}: {plural(open_count, 'open item')}"
                )
    for record in open_storms:
        out.append(
            f"- brainstorm {record['id']} {record.get('title', '')}{' (' + record['area'] + ')' if record.get('area') else ''}, nothing settled from it yet: {records.gist(record)}"
        )
    if open_storms:
        (later if active and not not_started else first).append(
            f'Pick up the brainstorm{plural_s(open_storms)} {", ".join(record["id"] + " " + record.get("title", "") for record in open_storms)}: work through the open questions and settle a design or decisions from it ("let\'s work on the brainstorm").'
        )
    if settle:
        first.append(with_ids('Settle the design questions marked settle-first before building on them ("walk the design questions").', settle))
    elif open_q:
        later.append(f'Decide or defer the {plural(open_q, "open design question")} when convenient ("walk the design questions").')
    others = []
    for rname, other in related_worktrees(worktree, here.rows):
        pass_entries, err = read_passes(other)
        if err:
            others.append(f"  - {rname}: pass log unreadable")
            continue
        live = [entry for entry in pass_entries if entry["f"].get("Status") in ("open", "ended")]
        others += [f"  - {rname} {entry['id']} {entry['title']} ({pass_word(entry)})" for entry in live]
    if others:
        out += ["- passes in progress elsewhere:", *others]
    if records.overview_due(recs):
        out.append("- " + re.sub(r"\[overview.md\]\(overview.md\)", "`overview.md`", records.overview_line(hub_dir)))
    for suggestion in records.suggestions(hub_dir)[:2]:
        later.append(f"Records: {suggestion}")
    if records.overview_stale(hub_dir):
        later.append('Refresh the feature overview: "refresh the overview".')
    return first, later


class WorkItem(NamedTuple):
    words: str
    repo: str
    step: str | None


PIECE_RE = re.compile(r"\*\*(.+?)\*\*(?:\s*\(([\w.-]+)\))?")


def plain_words(text):
    """The text's first clause without the record ids it cites or the words naming them."""
    rid = records.ID_RE.pattern
    text = re.sub(r"\s*\([^()]*\)", lambda match: "" if re.search(rid, match.group(0)) else match.group(0), text)
    text = re.sub(rf"(?i:\b(?:briefs?|specs?|decisions?|plans?|pieces|designs?)\s+)?{rid}(?:(?:,\s*|\s+and\s+){rid})*", "", text)
    text = re.sub(r"\s+([,.;:)])", r"\1", re.sub(r"\s+", " ", text)).strip()
    return build.label(re.sub(r"[,;:]+(?=[.,;:]|$)", "", text).strip(" ,.;:"))


def owned(text, repos, default):
    match = re.match(r"([\w.-]+):\s+", text)
    return (match.group(1), text[match.end() :]) if match and match.group(1) in repos else (default, text)


def piece_item(text, repos, default):
    match = PIECE_RE.match(text)
    if match:
        return WorkItem(match.group(1).strip(), match.group(2) or default, None)
    repo, text = owned(text, repos, default)
    return WorkItem(plain_words(text), repo, None)


def work_items(recs, repos, home):
    """("step", the active plans' steps) or ("piece", the active pieces records'
    pieces), each with its repository: a leading `repo:` or a `(repo)` after a
    piece's name, else the record's."""
    live = [record for record in recs if record.get("status") == "active"]
    plans = [record for record in live if record.get("type") == "plan"]
    if plans:
        return "step", [
            WorkItem(plain_words(text), repo, ids.part(record["id"], number))
            for record in plans
            for number, step in record_files.plan_steps(record).items()
            for repo, text in [owned(build.step_piece(step), repos, record.get("repo") or home)]
        ]
    return "piece", [
        piece_item(re.sub(r"^\d+\.\s+", "", step), repos, record.get("repo") or home)
        for record in live
        if record.get("type") == "pieces"
        for step in record_files.plan_steps(record).values()
    ]


STAGE_WORDS = {"happy-path": "the draft", build.SUBSUMPTION: f"the {build.SUBSUMPTION}"}


def doing(entries, milestone, stage):
    brief = milestone["f"].get("Brief")
    busy = [entry["title"] for entry in build.handoffs(entries) if entry["f"].get("Status") in build.OPEN and brief and entry["f"].get("Brief") == brief]
    return STAGE_WORDS.get(stage, f"the {stage} pass") + (f": {', '.join(busy)}" if busy else "")


def item_mark(log, item, built):
    """("[x]" | "[>]" | "[ ]", what is happening on it) from the log's milestone
    for the item, or a record entry that built the plan step."""
    if item.step and item.step in built:
        return "[x]", ""
    milestones = [
        milestone
        for milestone in build.milestones(log.entries)
        if milestone["f"].get("Status") != "abandoned"
        and (milestone["f"].get("Plan") == item.step if item.step else milestone["title"].lower() == item.words.lower())
    ]
    if not milestones:
        return "[ ]", ""
    view = build.milestone_view(log.path, milestones[-1])
    return ("[x]", "") if view.ready else ("[>]", doing(log.entries, milestones[-1], view.stage))


def marks(log, planned, repo):
    built = build.built_records(log.entries)
    return [(work_item.words, *item_mark(log, work_item, built)) for work_item in planned if work_item.repo == repo]


def worktree_progress(log, kind, marked):
    if marked and not log.err:
        return f"{sum(1 for _, mark, _ in marked if mark == '[x]')} of {plural(marked, kind)} done"
    rows = progress_rows(log)
    if rows is None:
        return "build log unreadable"
    done, total = build.totals(rows)
    return f"{done} of {total} requirements done" if total else "nothing built yet"


def counts_line(worktree):
    owed, parked = len(backlog_ledger.owed_followups(worktree)), len(backlog_ledger.feature_ideas(worktree))
    parts = ([f"owed here: {plural(owed, 'follow-up')}"] if owed else []) + ([f"parked: {plural(parked, 'idea')}"] if parked else [])
    return [f"  {' · '.join(parts)}"] if parts else []


def map_lines(here, mine, theirs):
    """Where the work sits across the feature, or [] with nothing to map: no
    steps or pieces for this worktree and no other worktrees."""
    if not here.featured:
        return []
    hub_dir = here.hub_dir
    home = config.repo_of(hub_dir).name
    kind, planned = work_items(here.recs, set(here.rows) | {here.own_repo, home}, home)
    marked = marks(mine, planned, here.own_repo)
    if not marked and not theirs:
        return []
    lines = [f"{record_files.feature_name(hub_dir) or 'feature'} · {here.own_repo} ({branch_or_head(here.worktree)})"]
    lines += [f"  {marker} {words}" + (f"  <- {note}" if note else "") for words, marker, note in marked]
    for log in theirs:
        lines.append(f"  {log.repo} ({branch_or_head(log.path)}): {worktree_progress(log, kind, marks(log, planned, log.repo))}")
    return lines + counts_line(here.worktree)


def map_block(lines):
    return ["```", *lines, "```", ""] if lines else []


def logged_briefs(entries, pass_entries=()):
    return {
        brief
        for brief in [*(entry["f"].get("Brief") or entry["f"].get("Record") for entry in entries), *(entry["f"].get("Piece") for entry in pass_entries)]
        if brief
    }


def briefs_in_scope(recs, own_repo, entries, pass_entries):
    named = logged_briefs(entries, pass_entries)
    return [
        record
        for record in recs
        if record.get("type") == "brief" and record.get("status") == "active" and (record.get("repo") in ("", None, own_repo) or record["id"] in named)
    ]


def unlogged_briefs(specs, entries, progress):
    accounted = logged_briefs(entries).union(*briefs_elsewhere(progress).values())
    return [record for record in specs if record["id"] not in accounted]


def start_building_steps(briefs):
    if not briefs:
        return []
    return [f"Start building {briefs[0]['id']}: cut its requirements into handoffs and send the first (the building skill)."]


def building_elsewhere_steps(elsewhere):
    if not elsewhere:
        return []
    where = ", ".join(os.path.basename(path) for path in elsewhere)
    return [f"The building happens in {where}; its next steps are in a status asked there."]


def first_building_steps(unlogged_briefs, elsewhere):
    return building_elsewhere_steps(elsewhere) or start_building_steps(unlogged_briefs)


def implementation_view(here, out, unreviewed, pass_steps, pass_entries, mine, progress, own_work):
    worktree, hub_dir = here.worktree, here.hub_dir
    first, later = build_block(worktree, out, unreviewed, mine, progress, render=build.checklist_lines)
    elsewhere = briefs_elsewhere(progress)
    entries = mine.entries
    recs, briefs = here.recs, own_work.briefs
    if own_work.unlogged_briefs:
        if not entries and not any(line.startswith("**Implementation:**") for line in out):
            out += ["", "**Implementation:** no handoffs logged in this worktree."]
        for record in own_work.unlogged_briefs:
            _, requirements = build.spec_requirements(hub_dir, record["id"])
            out.append(f"- {record['id']} {short(record.get('title', ''), 60)}: {len(requirements or {})} requirements, none logged as built")
    builds_elsewhere = not entries and bool(elsewhere)
    try:
        commits = build.branch_commits(worktree) if not builds_elsewhere and not mine.err else []
    except SystemExit as e:
        commits = []
        out.append(f"- Commits on the branch: could not be read: {e}")
    unlogged = [(step, subj) for step, subj in commits if not any(build.names_commit(entry, step) for entry in entries)]
    if commits:
        out.append(f"- Commits on the branch: {len(commits)}, {len(unlogged)} not in the build log" + (":" if unlogged else "."))
        for sha, subj in unlogged[:5]:
            out.append(f"  - `{sha[:9]}` {short(subj, 80)}")
        if len(unlogged) > 5:
            out.append(f"  - and {len(unlogged) - 5} earlier")
    if pass_entries:
        live = [entry for entry in pass_entries if entry["f"].get("Status") in ("open", "ended")]
        live = [entry for entry in live if not (entry["f"].get("Status") == "ended" and entry["f"].get("Note") == "no commits")]
        if live:
            out += ["- Passes in progress:", *(f"  - {pass_line(entry)}" for entry in live)]
    brief_ids = {record["id"] for record in briefs}
    areas = {record.get("area") for record in briefs if record.get("area")}
    area_of = {record["id"]: record.get("area") for record in recs}
    settle = []
    for check, questions, settle_first_questions in (
        open_checks(hub_dir, lambda check: set(check["records"]) & brief_ids or {area_of.get(record_id) for record_id in check["records"]} & areas)
        if hub_dir
        else []
    ):
        out += open_in_check(f"- {OPEN_ITEMS[check['kind']].capitalize()} open in {check['name']}: {len(questions)}", check, settle_first_questions)
        settle += settle_refs(check, settle_first_questions)
    for record in briefs:
        body = read_text(record["path"])
        open_count = len(brief_open_items(body))
        if open_count:
            out.append(f"- {record['id']} open items: {open_count}")
    mspecs = {brief for brief in (milestone["f"].get("Brief") for milestone in build.milestones(entries)) if brief}
    pass_steps = [step for step in pass_steps if not any(names_pass(step, entry) and entry["f"].get("Piece") in mspecs for entry in (pass_entries or []))]
    steps = first + pass_steps
    if settle:
        steps.append(with_ids('Settle the design questions marked settle-first that bear on what is being built ("walk the design questions").', settle))
    if unlogged and any(record.get("type") in build.BUILDABLE and record.get("status") == "active" for record in recs):
        steps.append(
            f'Log the {plural(unlogged, "commit")} already built, each against the requirements it covers or the record it built, so progress is counted: "log the built work".'
        )
        later = [step for step in later if not step.startswith("Next handoff")]
    steps += later
    if not entries and not unlogged:
        steps += first_building_steps(own_work.unlogged_briefs, elsewhere)
    return steps


def names_pass(step, entry):
    return entry["id"] in ids.mentions(step, ids.PASS)


def bullets(text):
    out, cur = [], None
    for line in text.splitlines():
        if re.match(r"^[-*] ", line):
            cur = line[2:].strip()
            out.append(cur)
        elif cur is not None and line.startswith("  ") and line.strip():
            out[-1] += " " + line.strip()
        elif not line.strip():
            cur = None
    return out


def overview_parts(hub_dir):
    """From overview.md: the Plan table's rows, the Open subsections, and each
    area's summary under By area. Older overviews without the Open subsections
    are read for a paragraph about disagreement."""
    parts = {"plan": [], "gaps": [], "disagreements": [], "areas": {}}
    text = read_text(paths.overview(hub_dir), missing="")
    parts["plan"] = [{k.lower(): v for k, v in row.items()} for row in table_rows(section(text, "Plan"))]
    open_text = section(text, "Open")
    if "### Disagreements" in open_text:
        parts["disagreements"] = [chunk for chunk in bullets(section(open_text, "Disagreements", 3)) if chunk.lower() != "none."]
        parts["gaps"] = [bullet for bullet in bullets(section(open_text, "Gaps", 3)) if bullet.lower() != "none."]
    else:
        for match in re.finditer(r"^([^\n-][^\n]*)\n+((?:[-*] .*\n(?:  .*\n)*)+)", open_text, re.M):
            head = match.group(1).lower()
            key = "mixed" if "gap" in head and "disagree" in head else "disagreements" if "disagree" in head else "gaps" if "gap" in head else None
            if key:
                parts.setdefault(key, []).extend(bullets(match.group(2)))
    by_area_text = section(text, "By area")
    for match in re.finditer(r"^### ([^\n]+)\n(.*?)(?=^### |\Z)", by_area_text, re.S | re.M):
        para = next((chunk.strip() for chunk in re.split(r"\n\s*\n", match.group(2)) if chunk.strip() and not chunk.strip().startswith(("-", "*"))), "")
        parts["areas"][match.group(1).strip().lower()] = re.sub(r"\s+", " ", para)
    return parts


def spec_facts(hub_dir, record, check_list):
    body = read_text(record["path"])
    mine = [check for check in check_list if is_design_check(check) and record["id"] in check["records"]]
    settle = [ref for check in mine for ref in settle_refs(check, open_questions(hub_dir, check["name"])[1])]
    base = body_section(body, "Baseline")
    item_count = len(brief_open_items(body))
    missing = ([] if mine else ["no design check"]) + ([f"{len(settle)} settle-first open"] if settle else []) + ([] if base else ["no Baseline"])
    return {"checks": mine, "settle": settle, "baseline": bool(base), "items": item_count, "missing": missing}


def area_states(recs):
    """[(area, decisions, design note)] for every area with active records."""
    out = []
    for area, decs, newest, later in records.area_designs(recs):
        if newest:
            note = f"design {newest['id']}" + (f", older than {plural(later, 'decision')}" if later else ", current")
        else:
            note = "no design"
        out.append((area or "feature-wide", decs, note))
    return out


def built_without_spec(row):
    match = re.match(r"built\b[\s,:;]*(.*)", row.get("built", ""), re.I)
    return match.group(1).strip(" ()") if match else None


def design_view(here, out, logs):
    """Whether the feature is ready to build: readiness per piece, each area's
    decisions and design, open questions by area, and the overview's gaps and
    disagreements. Returns the next steps, design only."""
    if here.hub_error:
        sys.exit(here.hub_error)
    hub_dir = here.hub_dir
    if not here.featured:
        out += ["", "**Design:** no feature records here or in a hub."]
        return ['Start a feature: "start a feature for <name>".']
    recs = here.recs
    check_list = records.checks(hub_dir)
    overview = overview_parts(hub_dir)
    record_ids = record_files.ids_of(recs)
    specs = {record["id"]: record for record in recs if record.get("type") == "brief" and record.get("status") == "active"}
    built = {}
    for log in logs:
        try:
            for row in build.progress(log.path, log.entries):
                built[row.spec] = f"{len(row.built)} of {len(row.items)} built"
        except SystemExit:
            pass
    steps, settle_all, nospec = [], [], []
    out += ["", "**Readiness:**" + ("" if overview["plan"] else " (no Plan table in the overview; by brief)")]
    named = set()
    for row in overview["plan"]:
        piece = row.get("piece", "?")
        sid = next(iter(ids.cited(row.get("brief") or row.get("spec", ""), record_ids, ids.BRIEF)), "")
        record = specs.get(sid)
        built_by = built_without_spec(row)
        if not record and built_by is not None:
            out.append(f"- {piece}: built without a brief" + (f" ({built_by})" if built_by else ""))
            continue
        if not record:
            out.append(f"- {piece}: no brief")
            nospec.append(piece)
            continue
        named.add(sid)
        facts = spec_facts(hub_dir, record, check_list)
        word = "ready" if not facts["missing"] else "not ready: " + ", ".join(facts["missing"])
        out.append(f"- {piece} ({sid}): {word}" + (f"; {built[sid]}" if sid in built else "") + (f"; {facts['items']} open items" if facts["items"] else ""))
        settle_all += facts["settle"]
        if "no design check" in facts["missing"]:
            steps.append(f'Design-check {sid} ({short(record.get("title", ""), 40)}): "design-check {sid}".')
        if not facts["baseline"]:
            steps.append(f'Fill {sid}\'s Baseline: the refactor to do first, or "Clean" with why.')
    for sid, record in specs.items():
        if sid in named:
            continue
        facts = spec_facts(hub_dir, record, check_list)
        word = "ready" if not facts["missing"] else "not ready: " + ", ".join(facts["missing"])
        out.append(
            f"- {sid} {short(record.get('title', ''), 50)}: {word}"
            + (f"; {built[sid]}" if sid in built else "")
            + (f"; {facts['items']} open items" if facts["items"] else "")
        )
        settle_all += facts["settle"]
        if "no design check" in facts["missing"]:
            steps.append(f'Design-check {sid}: "design-check {sid}".')
        if not facts["baseline"]:
            steps.append(f'Fill {sid}\'s Baseline: the refactor to do first, or "Clean" with why.')
    if nospec:
        steps.insert(0, f"Write the brief for {nospec[0]}, next in the plan without one" + (f" ({len(nospec) - 1} more after it)." if len(nospec) > 1 else "."))
    out += ["", "**Areas:**"]
    for area, decs, note in area_states(recs):
        out.append(f"- {area}: {plural(decs, 'active decision')}, {note}")
    area_of = {record["id"]: record.get("area") or "feature-wide" for record in recs}
    qlines, other = [], 0
    for check, questions, settle_first_questions in open_checks(hub_dir):
        if is_design_check(check):
            other += len(questions) - len(settle_first_questions)
        status_of = {record["id"]: record for record in recs}
        gone = [record_id for record_id in check["records"] if status_of.get(record_id, {}).get("status") == "superseded"]
        note = "; on " + ", ".join(f"superseded {record_id} (now {status_of[record_id].get('superseded_by')})" for record_id in gone) if gone else ""
        qlines += open_in_check(
            f"- {area_of.get(check['records'][0], '?') if check['records'] else '?'}: {check['name']}, {len(questions)} open{note}",
            check,
            settle_first_questions,
        )
        settle_all += settle_refs(check, settle_first_questions)
    if qlines:
        out += ["", "**Open questions:**"] + qlines
    mixed = overview.get("mixed", [])
    if overview["gaps"] or overview["disagreements"] or mixed:
        state = re.sub(r"^Overview: \[overview.md\]\(overview.md\), ", "", records.overview_line(hub_dir)).rstrip(".")
        out += ["", f"**From the overview** ({state}):"]
        for label, texts in (("gaps", overview["gaps"]), ("disagreements", overview["disagreements"]), ("gaps and disagreements", mixed)):
            if not texts:
                continue
            out.append(f"- {label}: {len(texts)}")
            if label != "gaps":
                out += [f"  - {short(text, 110)}" for text in texts[:6]] + ([f"  - and {len(texts) - 6} more"] if len(texts) > 6 else [])
    else:
        out += ["", "- " + re.sub(r"\[overview.md\]\(overview.md\)", "`overview.md`", records.overview_line(hub_dir))]
    active_rules = [rule for rule in record_files.read_scopes(here.worktree).items if rule.get("status") == "active"]
    if active_rules:
        out += ["", f'**Guidance:** {plural(active_rules, "active rule")}; say "what guidance have I given" to list them.']
    parked = backlog_ledger.feature_ideas(here.worktree)
    if parked:
        ideas_by_area = {}
        for idea in parked:
            ideas_by_area.setdefault(idea.get("area") or "feature-wide", []).append(idea["id"])
        out += [
            "",
            f'**Parked ideas:** {len(parked)} ({"; ".join(f"{area}: {len(item_ids)}" for area, item_ids in ideas_by_area.items())}); say "what ideas did we park" to list them with why and when.',
        ]
    settle_all = list(dict.fromkeys(settle_all))
    first = [with_ids('Settle the settle-first design questions ("walk the design questions").', settle_all)] if settle_all else []
    if overview["disagreements"] or mixed:
        count = len(overview["disagreements"]) + len(mixed)
        first.append(
            f"Resolve the {count} {'disagreements' if not mixed else 'gaps and disagreements'} the overview lists, each with a new or superseding record, then refresh it."
        )
    rolls = records.suggestions(hub_dir)
    tail = rolls + ([f"Decide or defer the {plural(other, 'other open design question')}."] if other else [])
    if records.overview_stale(hub_dir):
        tail.append('Refresh the overview: "refresh the overview".')
    return first + list(dict.fromkeys(steps)) + tail


def area_or_record(recs, name):
    """(the area, the record or None) --area text names: an area's name first,
    since a name can read as an id (plan-test as a PLAN id), else one of the records."""
    if not name.strip():
        sys.exit("--area needs the name of an area or the id of a record")
    area = records.slug(name)
    known = sorted({record.get("area") for record in recs if record.get("area")})
    if area == "feature-wide":
        return "", None
    if area in known:
        return area, None
    if not ids.resolve(name, record_files.ids_of(recs), *record_files.RECORD_KINDS):
        sys.exit(f"no area {name}; the areas are: {', '.join(known) or 'none'}")
    record = record_files.find_entry(recs, name, *record_files.RECORD_KINDS)
    return record.get("area", ""), record


def area_view(here, out, name, logs):
    if here.hub_error:
        sys.exit(here.hub_error)
    hub_dir = here.hub_dir
    recs = here.recs
    area, spec = area_or_record(recs, name)
    record_ids = record_files.ids_of(recs)
    label = (f"{spec['id']} {spec.get('title', '')}" if spec else "") + (f" (area {area or 'feature-wide'})" if spec else area or "feature-wide")
    out[0] = f"## Where {label} stands\n"
    mine = [record for record in recs if record.get("area", "") == area]
    mine_ids = {record["id"] for record in mine}
    overview = overview_parts(hub_dir)
    summ = overview["areas"].get((area or "feature-wide").lower())
    if summ:
        out += [summ, ""]
    live = [record for record in mine if record.get("status") == "active"]
    counts_by_type = {record_type: sum(1 for record in live if record.get("type") == record_type) for record_type in ("design", "brief", "plan", "decision")}
    type_counts = ", ".join(
        plural(counts_by_type[record_type], record_type)
        for record_type in ("design", "brief", "plan", "decision")
        if any(record.get("type") == record_type for record in live)
    )
    out.append(f"**Records:** {len(live)} active ({type_counts}), {len(mine) - len(live)} history.")
    for record in records.ordered([record for record in live if record.get("type") != "decision"]):
        out.append(f"- {record['id']} {record['type']}: {short(record.get('title', ''), 70)}")
    decs = [record for record in live if record.get("type") == "decision"]
    if decs:
        out += [f"- decisions: {len(decs)}", *id_lines(record_files.ids_of(decs))]
    steps, settle = [], []
    qs_lines = []
    for check, questions, settle_first_questions in open_checks(hub_dir, lambda check: set(check["records"]) & mine_ids):
        qs_lines += open_in_check(f"- {check['name']}: {len(questions)} open", check, settle_first_questions)
        settle += settle_refs(check, settle_first_questions)
    if qs_lines:
        out += ["", "**Open questions:**"] + qs_lines
    disagreements = [
        text for text in overview["disagreements"] + overview.get("mixed", []) if set(ids.cited(text, record_ids, *record_files.RECORD_KINDS)) & mine_ids
    ]
    if disagreements:
        out += ["", f"**Disagreements touching it:** {len(disagreements)}"] + [f"- {short(text, 110)}" for text in disagreements]
    guidance_rules = [rule for rule in guidance.active(record_files.feature_rules(hub_dir)) if (rule.get("area") or "") == area]
    if guidance_rules:
        out += ["", f"**Guidance:** {len(guidance_rules)}"] + [f"- {rule['id']}: {short(rule['rule'], 110)}" for rule in guidance_rules]
    parked = [item for item in backlog_ledger.feature_ideas(here.worktree) if (item.get("area") or "") == area]
    if parked:
        out += ["", f"**Parked ideas:** {len(parked)}"] + [
            f"- {item['id']}: {short(item.get('title', ''), 90)}"
            + (f" When: {backlog_ledger.prose(item, 'when')}." if backlog_ledger.prose(item, "when") else "")
            for item in parked
        ]
    specs = [spec] if spec else [record for record in live if record.get("type") == "brief"]
    prog, pass_lines = [], []
    for log in logs:
        where = f" ({log.name})" if log.name else ""
        try:
            rows = [progress_row for progress_row in build.progress(log.path, log.entries) if progress_row.spec in {spec_record["id"] for spec_record in specs}]
        except SystemExit:
            rows = []
        prog += as_bullets(build.progress_lines(rows), where)
        for entry in (entry for progress_row in rows for entry in progress_row.handoffs):
            if entry["f"].get("Status") == "stopped":
                steps.insert(0, f"Answer {entry['id']}'s question{where}: {stopped_question(entry)}")
        pass_entries, _ = read_passes(log.path)
        pass_lines += [
            f"- {pass_line(entry)}"
            for entry in pass_entries
            if entry["f"].get("Piece") in {spec_record["id"] for spec_record in specs} and entry["f"].get("Status") in ("open", "ended", "checked")
        ]
    if specs:
        out += ["", "**Build:**"] + (prog or [f"- {spec_record['id']}: nothing logged as built" for spec_record in specs])
    if pass_lines:
        out += ["", "**Passes:**"] + pass_lines
    if settle:
        steps.insert(0, with_ids('Settle the settle-first design questions ("walk the design questions").', settle))
    if disagreements:
        steps.append(f"Resolve the {plural(disagreements, 'disagreement')} touching it, each with a new or superseding record.")
    for spec_record in specs:
        facts = spec_facts(hub_dir, spec_record, records.checks(hub_dir))
        if "no design check" in facts["missing"]:
            steps.append(f"Design-check {spec_record['id']}.")
        if not facts["baseline"]:
            steps.append(f"Fill {spec_record['id']}'s Baseline.")
    if not specs and not spec:
        steps.append(f"No brief in {area or 'feature-wide'} yet; write one for its first piece when it is ready to build.")
    if decs and not any(record.get("type") == "design" for record in live) and len(decs) >= 3:
        steps.append(f"Roll its {len(decs)} decisions into a design that cites them.")
    return steps


def awaits_posting(row, note):
    return not rf.is_posted(row) or rf.stale_text(row, note)


def numbers_in_order(mids, numbers):
    return [numbers[mid] for mid in rf.in_number_order(mids, numbers)]


def post_queue(run, instr, numbers, findings, sections):
    posted, marks, groups = rf.read_posted(run), rf.read_instructions(run), rf.read_groups(run)
    credits = [mid for mid, sec in sections.items() if sec == "credit"]
    return numbers_in_order(
        (
            mid
            for mid in (*findings, *credits)
            if mid in numbers
            and mid not in groups
            and rf.plain_choice(instr, mid) == "post"
            and awaits_posting(posted.get(mid, {}), marks.get(mid, {}).get("note", ""))
        ),
        numbers,
    )


class FindingGroups(NamedTuple):
    unmarked: dict
    queue: list
    discuss: list
    post: list
    inprog: list
    new: list
    by_section: dict


def finding_groups(run, status, instr, numbers):
    sections, findings = rf.read_sections(run), rf.load_findings(run)
    unmarked, queue, discuss, inprog, new, by_section = {}, [], [], [], [], {}
    appended = rf.read_appended(run)
    post = post_queue(run, instr, numbers, findings, sections)
    for mid in rf.unmarked_findings(findings, status, instr, numbers, sections):
        unmarked.setdefault(sections[mid], []).append(numbers[mid])
    for mid in rf.open_findings(findings, status, instr, numbers):
        choice, finding_status = rf.plain_choice(instr, mid), rf.status_of(status, mid)
        sec = sections.get(mid, "")
        if sec in SECTION_NAMES:
            by_section.setdefault(sec, []).append(numbers[mid])
        if finding_status == "in-progress":
            inprog.append(numbers[mid])
        if choice in ("fix", "noted"):
            queue.append(numbers[mid])
        elif choice == "discuss":
            discuss.append(numbers[mid])
        if not choice and finding_status == "open" and mid in appended:
            new.append(numbers[mid])
    return FindingGroups(unmarked, queue, discuss, post, inprog, new, by_section)


def blockers_view(here, out, logs, run):
    worktree, hub_dir = here.worktree, here.hub_dir
    stopped = [
        f"- {entry['id']} ({entry['title']}){f' ({log.name})' if log.name else ''}: {stopped_question(entry, 'its question')}"
        for log in logs
        for entry in log.entries
        if entry["f"].get("Status") == "stopped"
    ]
    settle = [
        (check["name"], settle_refs(check, settle_first_questions))
        for check, _, settle_first_questions in (open_checks(hub_dir) if hub_dir else [])
        if settle_first_questions
    ]
    open_items = backlog_ledger.owed_followups(worktree)
    hidden = detached(worktree)
    fix = []
    if run:
        status, instr, numbers = rf.review_state(run)
        fix = finding_groups(run, status, instr, numbers).by_section.get("fix", [])
    steps = []
    if stopped:
        out += ["", "**Handoffs stopped on a question:**"] + stopped
        steps.append(f"Answer the question{plural_s(stopped)} of the stopped handoff{plural_s(stopped)}, record the answer, then resend {them(stopped)}.")
    if settle:
        out += ["", "**Settle-first design questions:**"] + [line for name, questions in settle for line in [f"- {name}:", *id_lines(questions)]]
        steps.append('Settle the settle-first design questions above ("walk the design questions").')
    if hidden:
        out += ["", DETACHED_NOTE]
    elif open_items:
        out += [""] + followup_lines(open_items, read_seen(worktree))
        steps.append(followups_step(open_items))
    if fix:
        out += ["", f"**Findings to fix before merging:** {len(fix)}", *id_lines(fix, "")]
        steps.append(f'Mark the finding{plural_s(fix)} in {SECTION_NAMES["fix"]} in `{paths.run_name(worktree, run)}`, then fix {them(fix)}: "work the queue".')
    if not steps and not hidden:
        out += ["", "Nothing blocking."]
    return steps


class Review(NamedTuple):
    status: dict
    instr: dict
    numbers: dict
    unreviewed: list
    fixes: int
    staged: list


def since_review(worktree, run, reviewed, head, out, steps):
    """(unreviewed commits as (sha, subject), fix commits) since the reviewed head."""
    unreviewed, fixes = [], []
    if reviewed and is_ancestor(worktree, reviewed, head):
        counts = {"fix": 0, "follow-up": 0, "narrow": 0, "format": 0, "merge": 0}
        for sha, kind, subj in stale_findings_script.classify_since(worktree, run, reviewed, head):
            if kind == "unreviewed":
                unreviewed.append((sha, subj))
            else:
                counts[kind] += 1
            if kind == "fix":
                fixes.append(sha)
        total = sum(counts.values()) + len(unreviewed)
        names = {
            "fix": ("fix", "fixes"),
            "follow-up": ("follow-up", "follow-ups"),
            "narrow": ("covered by a narrow review", "covered by narrow reviews"),
            "format": ("formatting only", "formatting only"),
            "merge": ("merge", "merges"),
        }
        parts = [f"{count} {names[kind][count != 1]}" for kind, count in counts.items() if count]
        out.append(
            f"**Since the review:** {total} commits ({', '.join(parts + ([f'{len(unreviewed)} not reviewed'] if unreviewed else [])) if total else 'none'})."
        )
        for sha, subj in unreviewed[-5:]:
            out.append(f"- not reviewed: `{sha[:9]}` {short(subj, 80)}")
        if len(unreviewed) > 5:
            out.append(f"- and {len(unreviewed) - 5} earlier")
    elif reviewed:
        out.append(f"**Since the review:** the reviewed commit `{reviewed[:9]}` is not an ancestor of HEAD (rebased?); a full review is needed.")
        steps.append("The branch was rebased since the review: run `/clerk-dev:review --full`.")
    return unreviewed, fixes


def unbuilt(reader):
    """True when the branch adds nothing to main: no commits past the remote
    main, or a HEAD the local main already holds, as when origin is unfetched."""
    try:
        if not build.branch_commits(reader.wt):
            return True
        main = backlog_ledger.main_of(reader.own)
    except SystemExit:
        return False
    return is_ancestor(reader.wt, "HEAD", main)


class OwnWork(NamedTuple):
    followups: list
    cleanups: list
    unlogged_briefs: list
    briefs: list


def own_work_of(here, reader, check, mine, progress, pass_entries):
    gone = set(record_files.ids_of(check.gone))
    briefs = briefs_in_scope(here.recs, here.own_repo, mine.entries, pass_entries)
    return OwnWork(
        backlog_ledger.owed_here(reader, backlog_ledger.FOLLOWUP),
        [item for item in backlog_ledger.owed_here(reader, backlog_ledger.CLEANUP) if item["id"] not in gone],
        unlogged_briefs(briefs, mine.entries, progress),
        briefs,
    )


def work_not_started(reader, run, mine, pass_log, own_work):
    pass_entries, pass_err = pass_log
    # A log that cannot be read is not an empty one.
    if run or mine.entries or mine.err or pass_entries or pass_err:
        return False
    # Briefs and brainstorms do not count: one may have been built by hand, and
    # either would keep such a branch from ever being offered a review.
    return bool(own_work.followups or own_work.cleanups) or unbuilt(reader)


def review_section(worktree, reader, run, head, out, not_started, entries):
    steps = []
    status = instr = numbers = {}
    reviewed = ""
    if run:
        target = rf.read_target(run)
        reviewed = target.head
        status, instr, numbers = rf.review_state(run)
        report_time = rf.report_time(run)
        when = report_time.strftime("%Y-%m-%d %H:%M") if report_time else "not finished"
        out.append(f"**Review:** `{paths.run_name(worktree, run)}` of {target.target or '?'}, reviewed up to `{reviewed[:9]}`, report from {when}.")
    elif not not_started and not unbuilt(reader):
        out.append("**Review:** none yet in this worktree.")
        steps.append('Run a review: `/clerk-dev:review` (or "review the branch").')
    feature = os.path.realpath(paths.latest(worktree, feature=True))
    if os.path.exists(rf.report_path(feature)):
        out.append(f"**Feature review:** `{paths.run_name(worktree, feature, feature=True)}` (the cross-repository check).")
    unreviewed, fixes = since_review(worktree, run, reviewed, head, out, steps)
    fix_growth = build.fix_growth_step(worktree, entries, reviewed, fixes) if fixes else None
    if fix_growth:
        steps.append(fix_growth)
    staged = git(worktree, "diff", "--cached", "--name-only").splitlines()
    unstaged = git(worktree, "diff", "--name-only").splitlines()
    if staged or unstaged:
        out.append(f"**Working tree:** {len(staged)} files staged, {len(unstaged)} with unstaged changes.")
    return Review(status, instr, numbers, unreviewed, len(fixes), staged), steps


def followups_here(worktree, reader, own, seen_at, own_work, out):
    if detached(worktree):
        out.append(DETACHED_NOTE)
        return
    if own_work.followups:
        out += followup_lines(own_work.followups, read_seen(worktree))
    else:
        done = len(backlog_ledger.owed_here(reader, backlog_ledger.FOLLOWUP, include_closed=True))
        out.append(f"**Follow-ups owed here:** none open ({done} done)." if done else "**Follow-ups owed here:** none.")
    out += owed_cleanup_lines(own_work.cleanups)
    if own and seen_at:
        write_seen(worktree, reader.own.name, seen_at)


def related_followups(here):
    own_repo = here.own_repo
    rel = []
    for name, other in related_worktrees(here.worktree, here.rows):
        if detached(other):
            rel.append(f"{name} not shown (HEAD is detached)")
            continue
        followups = backlog_ledger.owed_followups(other)
        from_me = [followup for followup in followups if origin_parts(followup)[0] == own_repo]
        rel.append(f"{name} {len(followups)} open" + (f" ({len(from_me)} from {own_repo})" if followups else ""))
    return rel


def followups_section(here, reader, own, seen_at, own_work, out):
    out.append("")
    followups_here(here.worktree, reader, own, seen_at, own_work, out)
    out += deferred_lines(here.worktree)
    rel = related_followups(here)
    if rel:
        out.append(f"**Follow-ups owed by related worktrees:** {'; '.join(rel)}.")


def pass_step(worktree, entry):
    status = entry["f"].get("Status")
    if status == "open":
        return f'Finish pass {entry["id"]} ({entry["title"]}), then "end the pass".'
    if status == "ended" and entry["f"].get("Note") != "no commits":
        return f'Check pass {entry["id"]}: "check the pass".'
    if status != "checked":
        return None
    label, left = pass_ledger.check_findings(worktree, entry) or ("", 0)
    return f'Triage pass {entry["id"]}\'s {plural(left, "open finding")}: "work the queue {label}", or `fix <finding> {label}`.' if left else None


def passes_section(worktree, pass_log, out):
    pass_entries, perr = pass_log
    if perr:
        out.append(f"**Passes:** the log could not be read: {perr}")
    elif pass_entries:
        more = f"; earlier ones in `{os.path.relpath(paths.passes(worktree), worktree)}`" if len(pass_entries) > 5 else ""
        out += [f"**Passes:** {len(pass_entries)}{more}:", *(f"- {pass_line(entry)}" for entry in pass_entries[-5:])]
    return pass_entries, [step for step in (pass_step(worktree, entry) for entry in pass_entries) if step]


def findings_section(worktree, run, review, followups, head, out):
    status, instr, numbers, unreviewed = review.status, review.instr, review.numbers, review.unreviewed
    findings = rf.load_findings(run)
    groups = finding_groups(run, status, instr, numbers)
    unmarked, queue, discuss, post, inprog, new = groups.unmarked, groups.queue, groups.discuss, groups.post, groups.inprog, groups.new
    try:
        _, moved = stale_findings_script.candidates(run, worktree)
    except SystemExit:
        moved = []
    numbered = sum(1 for mid in findings if mid in numbers)
    open_numbered = len(rf.open_findings(findings, status, instr, numbers))
    out.append("")
    out.append(f"**Findings:** {numbered} in the report, {numbered - open_numbered} closed (fixed, won't fix, deferred, ignored).")
    for sec, nums in unmarked.items():
        out += [f"- unmarked in {SECTION_NAMES[sec]}: {len(nums)}", *id_lines(nums)]
    if new:
        out += [f"- new since the first report, unmarked: {len(new)}; `grep -n '\\[new\\]' report.md` finds them", *id_lines(new)]
    if queue:
        out.append(f"- marked to fix, not yet fixed: {len(queue)}")
    if discuss:
        out.append(f"- marked to discuss: {len(discuss)}")
    if post:
        out += [f"- marked to post, not yet posted or changed since posting: {len(post)}", *id_lines(post)]
    if inprog:
        out += [f"- fix in progress (partly fixed or tests failed): {len(inprog)}", *id_lines(inprog)]
    if moved:
        out.append(f"- open findings whose code changed since the review and not yet cross-checked: {len(moved)}")

    steps = []
    if review.staged:
        steps.append('Review the staged changes before committing: "review the staged changes".')
    if unreviewed and len(unreviewed) <= 3:
        cmds = ", ".join(f"`/clerk-dev:review {'HEAD' if sha == head else sha[:9]}`" for sha, _ in unreviewed)
        steps.append(f"Review the unreviewed commit{plural_s(unreviewed)}, each added to this review: {cmds}.")
    elif unreviewed:
        steps.append(f'Review the {len(unreviewed)} unreviewed commits with an incremental review of the branch: "re-review the branch".')
    if moved:
        steps.append(f'Cross-check the finding{plural_s(moved)} whose code moved ({len(moved)}): "cross-check the findings".')
    n_unmarked = sum(len(group) for group in unmarked.values())
    if n_unmarked:
        steps.append(f"Mark the unmarked finding{plural_s(n_unmarked)} ({n_unmarked}) in `{paths.run_name(worktree, run)}`.")
    if queue:
        steps.append(f'Fix the finding{plural_s(queue)} marked to fix ({len(queue)}): "work the queue".')
    if discuss:
        steps.append(f'Decide the finding{plural_s(discuss)} marked for discussion ({len(discuss)}): "go through the discussions".')
    if post:
        steps.append(f'Post the finding{plural_s(post)} marked to post ({len(post)}): "post the review".')
    closable = numbers_in_order((mid for mid in rf.closable(run) if mid in numbers), numbers)
    if closable:
        steps.append(
            with_ids(
                f"Close the posted thread{plural_s(closable)} of {plural(closable, 'fixed finding')}; see Closing posted threads in the `review` skill.",
                closable,
            )
        )
    if inprog:
        steps.append(with_ids("Look at the fixes left in progress.", inprog))
    # Fixes are rechecked one finding at a time, never re-reviewed as a
    # branch; once triage is done, the final pass reads them all together.
    triage_left = sum(len(group) for group in unmarked.values()) + len(queue) + len(discuss) + len(post) + len(inprog)
    settled = not triage_left and not unreviewed and not followups and not detached(worktree)
    if review.fixes and settled:
        steps.append(
            f'Triage is done and {plural(review.fixes, "fix", form="fixes")} landed since the review: "do a final review pass" reads the branch once more at the merge bar.'
        )
    elif settled and load_script("final-report.py").stands(run):
        steps.append(DRAFT_PR_STEP)
    return steps


def purpose_lead(here):
    if here.on_main:
        return []
    purpose = branch_notes.branch_purpose(here.worktree)
    lines = [line.strip() for line in (purpose or "").splitlines() if line.strip()]
    builds = [line.split(":", 1)[1].strip() for line in lines if line.startswith("What this branch builds:")]
    lead = builds[0] if builds else next((line for line in lines if not line.startswith("Drafted ")), "")
    return [f"**Purpose:** {short(lead, 160)}", ""] if lead else []


def sentence(text):
    return text[:1].upper() + text[1:]


def numbered(number, step):
    marker = f"{number}. "
    return marker + step.replace("\n", "\n" + " " * len(marker))


def next_lines(steps, empty=None):
    if steps:
        return ["", "**Next:**"] + [numbered(number, step) for number, step in enumerate(steps, 1)]
    return ["", f"**Next:** {empty}"] if empty else []


def emit_view(worktree, out, strip):
    emit(worktree, re.sub(r"\n{3,}", "\n\n", "\n".join(out)), strip)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("worktree", nargs="?", default=".")
    parser.add_argument("--run")
    parser.add_argument("--no-mark", action="store_true")
    parser.add_argument(
        "--focus",
        choices=("all", "design", "implementation", "review", "blockers"),
        default="all",
        help="design: readiness to build; implementation: building progress and its next steps only; review: the review only; blockers: what blocks the work",
    )
    parser.add_argument("--area", help="one area by name, else a record's id as typed, for one piece and its area")
    parser.add_argument("--setup", action="store_true", help="only what the worktree is missing for a feature work session")
    parser.add_argument("--map", action="store_true", help="only where the work sits across the feature")
    args = parser.parse_args()
    worktree = git(args.worktree, "rev-parse", "--show-toplevel") or os.path.realpath(args.worktree)
    run = rf.review_run(worktree, args.run)
    branch = branch_or_head(worktree)
    head = git(worktree, "rev-parse", "HEAD")
    out = []
    here = here_of(worktree)
    if (problems := name_gaps(here)) and not args.setup:
        sys.exit(problems[0])
    mine = read_build(worktree)
    strip = "" if args.setup else lifecycle.strip(worktree, args.run)
    if args.map:
        emit(worktree, "\n".join(map_lines(here, mine, builder_logs(worktree, here.rows))), strip)
        return
    gaps = setup_gaps(here, mine.entries)
    if args.setup:
        emit(worktree, "\n".join(f"- {gap}" for gap in gaps) if gaps else "Setup: complete.")
        return
    theirs = builder_logs(worktree, here.rows)
    lead = {"implementation": "the implementation in ", "design": "the design of "}.get(args.focus, "")
    out.append(f"## What blocks {here.own_repo} ({branch})\n" if args.focus == "blockers" else f"## Where {lead}{here.own_repo} stands ({branch})\n")
    if args.focus == "all" and args.area is None:
        out += map_block(map_lines(here, mine, theirs))
    out += setup_lines(gaps)
    if args.focus == "blockers":
        out += next_lines(blockers_view(here, out, [mine] + theirs, run))
        emit_view(worktree, out, strip)
        return
    progress = builders_progress(theirs)
    reader = backlog_ledger.Reader(worktree)
    seen_at, own = seen_mark_and_items(reader, not args.no_mark)
    check = gone_check(reader)
    pass_log = read_passes(worktree)
    own_work = own_work_of(here, reader, check, mine, progress, pass_log[0])
    not_started = work_not_started(reader, run, mine, pass_log, own_work)
    if not_started and args.focus == "all":
        out += purpose_lead(here)
    if args.focus == "design" or args.area is not None:
        logs = [mine] + theirs
        steps = area_view(here, out, args.area, logs) if args.area is not None else design_view(here, out, logs)
        out += next_lines(list(dict.fromkeys(steps)), "nothing pending.")
        emit_view(worktree, out, strip)
        return

    review, review_steps = review_section(worktree, reader, run, head, out, not_started, mine.entries)
    followups_section(here, reader, own, seen_at, own_work, out)
    open_items = list(filter(backlog_ledger.is_open, own))
    chores = backlog_section(here, reader, open_items, check, out)
    pass_entries, pass_steps = passes_section(worktree, pass_log, out)
    notes = next_step_lines(pass_entries, mine.entries)
    start_step = spin_up_step(open_items, branch) if here.on_main else PURPOSE_START
    if args.focus == "implementation":
        out[:] = [out[0]] + setup_lines(gaps) + [line for line in out[1:] if line.startswith("**Working tree")]
        steps = implementation_view(here, out, review.unreviewed, pass_steps, pass_entries, mine, progress, own_work)
        out += notes
        out += next_lines(steps, "nothing pending in the building.")
        emit_view(worktree, out, strip)
        return
    out += notes
    owed = owed_steps(own_work)
    if args.focus == "all":
        bfirst, blater = build_block(worktree, out, review.unreviewed, mine, progress)
        first, later = feature_block(here, out, not_started)
        out += rerouted_lines(here)
        if not_started:
            # Not started means no build, pass, or review run, so those add no steps here.
            unbuilt_briefs = own_work.unlogged_briefs if unbuilt(reader) else []
            start = first + first_building_steps(unbuilt_briefs, briefs_elsewhere(progress)) + owed
            steps = (start or [sentence(start_step)]) + later + optional(chores)
        else:
            steps = owed + bfirst + pass_steps + first + review_steps + chores + blater + later
    else:
        steps = owed + review_steps + chores
    steps += findings_section(worktree, run, review, own_work.followups, head, out) if run else []
    out += next_lines(steps, start_step if not_started else "nothing pending.")
    emit(worktree, "\n".join(out), strip)


if __name__ == "__main__":
    main()
