#!/usr/bin/env python3
"""Where a worktree's review work stands, from files and git only.

Usage: status.py [WORKTREE] [--run LABEL] [--no-mark] [--focus all|design|implementation|review|blockers] [--area NAME|BRIEF-52]
       status.py [WORKTREE] --setup
       status.py [WORKTREE] --map

Every view but --setup starts with the feature's lifecycle strip (lifecycle.py)
as its first line, when the worktree has a feature.

--focus design prints whether the feature is ready to build: readiness per
piece of the overview's plan (brief, design check, settle-first questions,
Baseline, how far built), each area's decisions and design, open questions by
area (flagging checks of superseded records), and the overview's gaps and
disagreements. --area prints one area, or one brief (a piece) and its area:
the overview's summary of it, its records, open questions, the disagreements
that name its records, build progress and passes on its briefs.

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
    formatting only, not a merge; plus staged and unstaged changes;
  - this worktree's open follow-ups, marking the ones added since the last
    status (remembered in the ledger's status-seen-backlog);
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

  - the setup gaps first, under Setup, when there are any (see --setup);
  - open deferred items (deferred.py) after the follow-ups: the
    count, and each item's id, text, and Revisit;
  - the Note of each open pass and open handoff, the next-step note a
    checkpoint left, under Next-step notes.
  - Rerouted, when a record's note or the branch notes has a note starting
    `rerouted:` (an answer recorded in the wrong place): the count, and which.

--setup prints only what a feature work session is missing, one line each with
what to do, or "Setup: complete.": the move of plugin files left in the old
layout (migrate-layout.py); a Purpose in the branch notes; a hub and
feature when the worktree has a build log or passes, or another worktree names
it in its workspace and holds feature records; a review workspace when
records, briefs, or follow-ups name other repositories (or it lacks a row for
one); workspace rows whose worktree is missing; a plan with a done line on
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
import argparse, datetime, os, re, subprocess, sys
from typing import NamedTuple
from records import DESIGN_CHECK, OPEN_ITEMS, body_section, brief_open_items, load_script, open_checks, open_questions, plural, plural_s, section, settle_refs, started, this_repo
from gitutil import branch_name, git, worktrees
from markdown import table_rows
from ledgers import builder_logs, read_build, read_passes, related_worktrees, workspace_rows
import ids, lifecycle, paths
import run_files as rf

stale_findings_script = load_script("stale-findings.py")
backlog_script = load_script("backlog.py")
not_done = load_script("items.py").not_done

SECTION_NAMES = dict(zip(rf.TRIAGE_SECTIONS, ("Fix before merging", "Worth a look", "Already on main", "Cleanup and refactoring"), strict=True))
DRAFT_PR_STEP = "Draft the pull request description: \"draft the PR description\" writes one per repository for you to post."

def emit(worktree, text, strip=""):
    text = "\n".join(part for part in (strip, text) if part)
    if not text: return
    try: text = load_script("records.py").gloss(worktree, text)
    except SystemExit: pass
    print(text)

def short(text, limit=90):
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"

def origin_repo(item): return re.split(r"[ @]", item.get("origin", ""))[0]

def hub_feature_elsewhere(worktree, rows):
    """A worktree holding feature records that names this one in its review
    workspace, or that this one's workspace names: the hub it should point at."""
    real = os.path.realpath(worktree)
    near = [linked.path for linked in worktrees(worktree)]
    mine = set(rows.values())
    for path in dict.fromkeys([*rows.values(), *near]):
        if path != real and os.path.isdir(path) and started(path) and (path in mine or real in workspace_rows(path).values()): return path

def other_repos(worktree, rows, hub_dir):
    """Repositories other than this one that its active records and open
    follow-ups name."""
    records_script = load_script("records.py"); own_repo = this_repo(worktree, rows)
    named = {record.get("repo") for record in (records_script.records(hub_dir) if hub_dir and records_script.started(hub_dir) else []) if record.get("type") != "brainstorm" and record.get("status") == "active"}
    named |= {origin_repo(followup) for followup in backlog_script.owed_followups(worktree)}
    return sorted(name for name in named if name and name != own_repo)

def plan_gaps(hub_dir):
    records_script = load_script("records.py"); recs = records_script.records(hub_dir)
    if not any(record.get("type") == "brief" and record.get("status") == "active" for record in recs): return []
    plans = [record for record in recs if record.get("type") == "plan" and record.get("status") == "active"]
    if not plans: return ["no active plan: propose the milestones to the user and record them as a plan (the feature skill)"]
    out = []
    for record in plans:
        steps = records_script.plan_steps(record)
        if not steps: out.append(f"plan {record['id']} has no numbered steps: add the milestones in a new plan superseding it (the feature skill)"); continue
        bare = [str(number) for number, text in steps.items() if not re.search(r"\bdone\b", text, re.I)]
        if bare: out.append(f"plan {record['id']} has no done line on step{plural_s(bare)} {', '.join(bare)}: supersede it with a plan that gives each step one (the feature skill)")
    return out

def milestone_drift(worktree, hub_dir, entries):
    records_script, build_script = load_script("records.py"), load_script("build.py")
    out = []
    try:
        for milestone in build_script.milestones(entries):
            ref = milestone["f"].get("Plan")
            if not ref or milestone["f"].get("Status") == "abandoned" or build_script.milestone_view(worktree, milestone).ready: continue
            record, text = records_script.plan_step(hub_dir, ref)
            who, fix = f"{milestone['id']} points at plan step {ref}", "; point its Plan line in the build log at the current plan's step, or abandon it (build.py abandon)"
            if not record: out.append(f"{who}, but no plan has that id{fix}")
            elif record.get("status") != "active": out.append(f"{who}, but {record['id']} is {record.get('status')}" + (f" by {record['superseded_by']}" if record.get("superseded_by") else "") + fix)
            elif text is None: out.append(f"{who}, but {record['id']} has no such step{fix}")
    except SystemExit: pass
    return out

def setup_gaps(worktree, rows, built):
    """What a feature work session in this worktree is missing, one line each
    with what to do. Reads only; never writes."""
    records_script = load_script("records.py"); gaps = []
    migrate_script = load_script("migrate-layout.py")
    if migrate_script.old_names(worktree): gaps.append(f"old file layout in .clerk-dev/: move it with python3 {os.path.abspath(migrate_script.__file__)} {worktree} (--dry-run first)")
    purpose, _ = records_script.branch_notes(worktree)
    if not purpose: gaps.append("Purpose: " + ("the branch notes have no Purpose" if purpose is not None else "no .clerk-dev/branch-notes.md") + "; draft it as tracking.md's Branch notes describes and show it to the user")
    manifest = f"the workspace manifest ({os.path.relpath(paths.workspace(worktree), worktree)})"
    missing = [(name, path) for name, path in rows.items() if not os.path.isdir(path)]
    gaps += [f"workspace row {name}: {path} does not exist; fix the row in {manifest} or create the worktree" for name, path in missing]
    declared, _ = records_script.workspace(worktree)
    if declared and os.path.realpath(os.path.expanduser(declared)) not in rows.values() and not os.path.isdir(os.path.expanduser(declared)):
        gaps.append(f"hub {declared} (the Hub line of {manifest}) does not exist; fix the line")
    try: hub_dir = records_script.hub(worktree)
    except SystemExit: hub_dir = None
    featured = bool(hub_dir) and records_script.started(hub_dir)
    if hub_dir and not featured:
        elsewhere = hub_feature_elsewhere(worktree, rows)
        passes, _ = read_passes(worktree)
        if elsewhere: gaps.append(f"feature records are in {elsewhere} but this worktree has no hub; add a `Hub:` line to {manifest} (skills/review/workspace-manifest.md)")
        elif built or passes: gaps.append("this worktree has a " + ("build log" if built else "pass log") + " but no feature; start one: records.py start <worktree> \"<name>\" (the feature skill)")
    named = other_repos(worktree, rows, hub_dir)
    if named:
        have = set(rows)
        if not rows: gaps.append(f"records or follow-ups name {', '.join(named)} but there is no review workspace; set one up as skills/review/workspace-manifest.md describes")
        elif missing := sorted(set(named) - have): gaps.append(f"records or follow-ups name {', '.join(missing)} but the review workspace has no row for {them(missing)}; add {'one' if len(missing) == 1 else 'rows'}")
    if featured: gaps += plan_gaps(hub_dir) + milestone_drift(worktree, hub_dir, built)
    return gaps

def setup_lines(gaps):
    return ["**Setup:**"] + [f"- {gap}" for gap in gaps] + [""] if gaps else []

def next_step_lines(passes, entries):
    live = [entry for entry in passes if entry["f"].get("Status") == "open"] + [entry for entry in entries if entry["f"].get("Status") in load_script("build.py").OPEN]
    notes = [f"- {entry['id']} {entry['title']}: {entry['f']['Note']}" for entry in live if entry["f"].get("Note")]
    return ["", "**Next-step notes:**"] + notes if notes else []

def deferred_lines(worktree):
    items = not_done(load_script("items.py").read(paths.deferred(worktree)))
    return [f"**Deferred items:** {len(items)} open."] + [f"- {item['id']}: {short(item['text'])}" + (f" (revisit: {item['fields']['Revisit']})" if item["fields"].get("Revisit") else "") for item in items] if items else []

REROUTED_RE = re.compile(r"^\s*(?:[-*]\s+)?(?:\d{4}-\d{2}-\d{2}\.?\s+)?rerouted:", re.I)

def rerouted_lines(worktree):
    records_script = load_script("records.py")
    try: recs = records_script.records(records_script.hub(worktree))
    except SystemExit: recs = []
    rerouted = [record["id"] for record in recs if REROUTED_RE.match(record.get("note", "")) or any(REROUTED_RE.match(line) for line in records_script.parse(record["path"])[1].splitlines())]
    in_notes = sum(1 for line in rf.read_text(paths.notes(worktree)).splitlines() if REROUTED_RE.match(line))
    where = rerouted + ([f"{in_notes} in the branch notes"] if in_notes else [])
    return ["", f"**Rerouted:** {len(rerouted) + in_notes}: {', '.join(where)}."] if where else []

def pass_word(entry):
    """A pass's state in a few words: open, ended, or its check's result."""
    fields = entry["f"]; status = fields.get("Status", "")
    if status == "ended": return "ended, not checked" + (" (no commits)" if fields.get("Note") == "no commits" else "")
    if status != "checked": return status
    check = fields.get("Check") or ""
    check_counts = load_script("passes.py").counts(check)
    if check_counts is None: return "checked, " + check.split(";")[-1].strip()
    total = sum(check_counts.values())
    return "checked, clean" if total == 0 else f"checked, {plural(total, 'finding')} in `{load_script('passes.py').check_label(entry)}`"

def pass_line(entry):
    return f"{entry['id']} {entry['title']} {pass_word(entry)}"


def read_seen(worktree):
    pairs = [line.split() for line in rf.read_text(paths.seen_backlog(worktree)).splitlines()]
    return {pair[0]: int(pair[1]) for pair in pairs if len(pair) == 2 and pair[1].isdigit()}

def write_seen(worktree, seen):
    try: open(paths.seen_backlog(worktree), "w", encoding="utf-8").write("".join(f"{repo} {number}\n" for repo, number in sorted(seen.items())))
    except OSError: pass

def highest(items):
    out = {}
    for item in items: out[item["owner"]] = max(out.get(item["owner"], 0), ids.number(item["id"]))
    return out

def is_new(item, seen): return item["owner"] in seen and ids.number(item["id"]) > seen[item["owner"]]

DETACHED_NOTE = "HEAD is detached; follow-ups owed here not shown."

def detached(worktree): return not backlog_script.branch_of(worktree)

def followups_step(open_items): return f"Work the open follow-up{plural_s(open_items)} ({len(open_items)}): \"go through the follow-ups\"."

def followup_lines(open_items, seen):
    new = [item for item in open_items if is_new(item, seen)]
    lines = [f"**Follow-ups owed here:** {len(open_items)} open" + (f", {len(new)} new since the last status" if new else "") + "."]
    for item in open_items:
        tag = " (new)" if is_new(item, seen) else ""
        lines.append(f"- {item['qualified']}: {short(item.get('title', ''))} ({item.get('origin') or 'source unknown'}){tag}")
    return lines


def item_line(item, *notes): return f"{item['qualified']}: {short(item.get('title', ''), 80)} ({', '.join([backlog_script.kind_name(item), *notes])})"

def them(items): return "it" if len(items) == 1 else "them"

def listed(items): return ", ".join(item["qualified"] for item in items)

def kind_counts(items):
    counts = [(backlog_script.NAMES[kind], sum(1 for item in items if item.get("kind") == kind)) for kind in backlog_script.KINDS]
    return ", ".join(plural(count, name) for name, count in counts if count)

def gone_line(item, main): return f"- gone: {item_line(item, item['removes'] + ' is gone from ' + main)}"

def cleanup_lines(reader):
    try: main, gone = backlog_script.gone_cleanups(reader)
    except SystemExit as e: return [f"- cleanups not checked: {e}"], []
    if not gone: return [], []
    main = backlog_script.remote_ref(main)
    lines = [gone_line(item, main) for item in gone] + [f"- {backlog_script.fetch_line(reader.own)}"]
    return lines, [f"Mark the cleanup{plural_s(gone)} {listed(gone)} done: {'its' if len(gone) == 1 else 'their'} code is gone from {main}."]

def oldest(items): return sorted(items, key=lambda item: (item.get("date", ""), ids.number(item["id"])))[:3]

def takeable(items):
    return [item for item in items if item.get("kind") == backlog_script.FOLLOWUP and (item.get("scope") == backlog_script.NEW or item["orphaned"])]

def backlog_section(worktree, reader, own, out):
    items = list(filter(backlog_script.is_open, own))
    if not items: return []
    lines = [f"**Backlog:** {len(items)} open ({kind_counts(items)})."]
    lines += [f"- oldest: {item_line(item, 'since ' + (item.get('date') or 'an unknown date'))}" for item in oldest(items)]
    orphans = [item for item in items if item["orphaned"]]
    lines += [f"- orphaned: {item_line(item, 'from ' + item['scope'] + ', branch gone')}" for item in orphans]
    steps = [f"Rescope the orphaned item{plural_s(orphans)} {listed(orphans)} to new work, or drop {them(orphans)} with a reason."] if orphans else []
    clines, csteps = cleanup_lines(reader)
    lines += clines; steps += csteps
    branch = backlog_script.branch_of(worktree)
    takeable_items = takeable(items) if branch else []
    lines += [f"- could take up here: {item_line(item, 'new work' if item.get('scope') == backlog_script.NEW else 'orphaned', item.get('origin') or 'source unknown')}" for item in takeable_items]
    if takeable_items: steps.append(f"Take up the follow-up{plural_s(takeable_items)} {listed(takeable_items)} on this branch by rescoping {them(takeable_items)} to {branch}, or leave {them(takeable_items)} for later.")
    out += [""] + lines
    return steps

def number_list(nums):
    return f"{', '.join(nums[:12])}{', …' if len(nums) > 12 else ''}"

def as_bullets(lines, suffix=""):
    return [f"- {line.strip()}{suffix}" if not line.startswith(" ") else f"  - {line.strip()}" for line in lines]

def progress_list(rows):
    return as_bullets(load_script("build.py").progress_lines(rows))

def relink_lines(worktree, log):
    build_script = load_script("build.py")
    lines, steps = [], []
    count = len(log.relinked)
    if count: lines.append(f"- Build log: {plural(count, 'entry', form='entries')} re-pointed after a rebase ({', '.join(log.relinked)})")
    for entry in log.unlinked:
        lines.append(f"- Build log: {entry['id']} unlinked, its commit {entry['f']['Commit']} is not on the branch: {build_script.unlinked_reason(entry)}")
        steps.append(f"Re-link {entry['id']} ({entry['title']}) by hand to the commit that built it: \"re-link {entry['id']} to <sha>\".")
    if build_script.landed(worktree, log.entries): lines.append("- Build log: the branch is merged; its log is history and is no longer re-pointed.")
    return lines, steps

def is_design_check(check): return check["kind"] == DESIGN_CHECK

def stopped_question(entry, default=""): return entry["multi"]["Question"][-1] if entry["multi"]["Question"] else default

def build_block(worktree, out, unreviewed, mine, theirs, render=progress_list):
    build_script = load_script("build.py")
    first, later, elsewhere = [], [], {}
    others = []
    for log in theirs:
        rows, err = [], log.err
        if log.entries and not err:
            try: rows = build_script.progress(log.path, log.entries)
            except SystemExit as e: err = str(e)
        if err:
            others.append(f"{log.name}: build log unreadable"); continue
        if log.entries: elsewhere[log.path] = {row.spec for row in rows}
        others += [f"{log.name}: {line.strip()}" for line in build_script.progress_lines(rows) if not line.startswith(" ")]
    entries, err = mine.entries, mine.err
    rows, lines = [], []
    if entries and not err:
        try: rows = build_script.progress(worktree, entries); lines = render(rows)
        except SystemExit as e: err = str(e)
    if err:
        out.append(""); out.append(f"**Implementation:** the build log could not be read: {err}"); return first, later, elsewhere
    if not entries and not others: return first, later, elsewhere
    out.append("")
    out.append("**Implementation:**" + ("" if entries else " nothing built in this worktree yet."))
    out += lines
    rlines, rsteps = relink_lines(worktree, mine) if entries else ([], [])
    out += rlines
    out += [f"- {other}" for other in others]
    mlines, msteps = build_script.milestone_lines(worktree, entries) if entries else ([], [])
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
    built = [entry for entry in entries if entry["f"].get("Status") == "done" and any(build_script.names_commit(entry, sha) for sha, _ in unreviewed)]
    if built:
        later.insert(0, f"Check the {plural(built, 'handoff')} built since the last review ({', '.join(entry['id'] for entry in built)}): a pass review, or \"re-review the branch\".")
    for row in rows:
        spec, partial, left = row.spec, row.partial, row.not_started
        if partial: later.append(f"Finish the partial requirement{plural_s(partial)} of {spec}: {build_script.compress(spec, partial)}.")
        if left and not row.busy:
            next_step = "; ".join(f"{ids.ref(spec, number)} {short(row.items[number], 70).rstrip('.')}" for number in left[:3])
            later.append(f"Next handoff for {spec}, from what is not started ({plural(left, 'requirement')}; the plan and the brief's order decide): {next_step}.")
    return first, later, elsewhere

def unsettled_brainstorms(recs):
    cited = {cited_id for record in recs for cited_id in ids.records_in(record.get("from", ""))}
    return [record for record in recs if record.get("type") == "brainstorm" and not any(ids.same(record["id"], cited_id) for cited_id in cited)]

def feature_block(worktree, rows, out):
    first, later = [], []
    records_script = load_script("records.py")
    try: hub_dir = records_script.hub(worktree)
    except SystemExit as e:
        out.append(f"**Feature:** {e}"); return first, later
    if not records_script.started(hub_dir): return first, later
    name = records_script.feature_name(hub_dir) or "feature"
    recs = records_script.records(hub_dir)
    active = {}
    for record in recs:
        if record.get("type") != "brainstorm" and record.get("status") == "active": active[record["type"]] = active.get(record["type"], 0) + 1
    order = ("design", "decision", "pieces", "plan", "brief")
    where = "" if os.path.realpath(hub_dir) == os.path.realpath(worktree) else f", records in {hub_dir}"
    out.append("")
    open_storms = unsettled_brainstorms(recs)
    counts = [plural(active[kind], f"active {kind}", form=f"active {kind}" if kind == "pieces" else None) for kind in order if kind in active] or ['none active']
    if open_storms: counts.append(plural(open_storms, "open brainstorm"))
    out.append(f"**Feature:** {name}: {plural(recs, 'record')} ({', '.join(counts)}){where}.")
    settle, open_q = [], 0
    for check, questions, settle_first_questions in open_checks(hub_dir):
        if is_design_check(check): open_q += len(questions)
        area = next((record.get("area") for record in recs if check["records"] and record["id"] == check["records"][0] and record.get("area")), "")
        out.append(f"- {OPEN_ITEMS[check['kind']]} open in {check['name']}{' (' + area + ')' if area else ''}: {len(questions)}" + (f", settle-first: {', '.join(settle_first_questions)}" if settle_first_questions else ""))
        if settle_first_questions: settle.append(f"{check['name']} ({', '.join(settle_first_questions)})")
    for record in recs:
        if record.get("type") == "brief" and record.get("status") == "active":
            body = open(record["path"], encoding="utf-8").read()
            open_count = len(brief_open_items(body))
            if open_count: out.append(f"- {record['id']} {short(record.get('title', ''), 50)}{' (' + record['area'] + ')' if record.get('area') else ''}: {plural(open_count, 'open item')}")
    for record in open_storms:
        out.append(f"- brainstorm {record['id']} {record.get('title', '')}{' (' + record['area'] + ')' if record.get('area') else ''}, nothing settled from it yet: {records_script.gist(record)}")
    if open_storms:
        (later if active else first).append(f"Pick up the brainstorm{plural_s(open_storms)} {', '.join(record['id'] + ' ' + record.get('title', '') for record in open_storms)}: work through the open questions and settle a design or decisions from it (\"let's work on the brainstorm\").")
    if settle: first.append(f"Settle the design questions marked settle-first before building on them: {'; '.join(settle)} (\"walk the design questions\").")
    elif open_q: later.append(f"Decide or defer the {plural(open_q, 'open design question')} when convenient (\"walk the design questions\").")
    others = []
    for rname, other in related_worktrees(worktree, rows):
        pass_entries, err = read_passes(other)
        if err: others.append(f"{rname}: pass log unreadable"); continue
        live = [entry for entry in pass_entries if entry["f"].get("Status") in ("open", "ended")]
        if live: others.append(", ".join(f"{rname} {entry['id']} {entry['title']} ({pass_word(entry)})" for entry in live))
    if others: out.append(f"- passes in progress elsewhere: {'; '.join(others)}")
    if len(recs) >= 5: out.append("- " + re.sub(r"\[overview.md\]\(overview.md\)", "`overview.md`", records_script.overview_line(hub_dir)))
    for suggestion in [suggestion for suggestion in records_script.suggestions(hub_dir) if not suggestion.startswith("The overview")][:2]:
        later.append(f"Records: {suggestion}")
    if any(suggestion.startswith("The overview") for suggestion in records_script.suggestions(hub_dir)):
        later.append("Refresh the feature overview: \"refresh the overview\".")
    return first, later

class WorkItem(NamedTuple):
    words: str
    repo: str
    step: str | None

PIECE_RE = re.compile(r"\*\*(.+?)\*\*(?:\s*\(([\w.-]+)\))?")

def plain_words(text):
    """The text's first clause without the record ids it cites or the words naming them."""
    rid = load_script("records.py").ID_RE.pattern
    text = re.sub(r"\s*\([^()]*\)", lambda match: "" if re.search(rid, match.group(0)) else match.group(0), text)
    text = re.sub(rf"(?i:\b(?:briefs?|specs?|decisions?|plans?|pieces|designs?)\s+)?{rid}(?:(?:,\s*|\s+and\s+){rid})*", "", text)
    text = re.sub(r"\s+([,.;:)])", r"\1", re.sub(r"\s+", " ", text)).strip()
    return load_script("build.py").label(re.sub(r"[,;:]+(?=[.,;:]|$)", "", text).strip(" ,.;:"))

def owned(text, repos, default):
    match = re.match(r"([\w.-]+):\s+", text)
    return (match.group(1), text[match.end():]) if match and match.group(1) in repos else (default, text)

def piece_item(text, repos, default):
    match = PIECE_RE.match(text)
    if match: return WorkItem(match.group(1).strip(), match.group(2) or default, None)
    repo, text = owned(text, repos, default)
    return WorkItem(plain_words(text), repo, None)

def work_items(hub_dir, repos, home):
    """("step", the active plans' steps) or ("piece", the active pieces records'
    pieces), each with its repository: a leading `repo:` or a `(repo)` after a
    piece's name, else the record's."""
    records_script, build_script = load_script("records.py"), load_script("build.py")
    live = [record for record in records_script.records(hub_dir) if record.get("status") == "active"]
    plans = [record for record in live if record.get("type") == "plan"]
    if plans:
        return "step", [WorkItem(plain_words(text), repo, ids.ref(record["id"], number)) for record in plans for number, step in records_script.plan_steps(record).items()
                        for repo, text in [owned(build_script.step_piece(step), repos, record.get("repo") or home)]]
    return "piece", [piece_item(re.sub(r"^\d+\.\s+", "", step), repos, record.get("repo") or home)
                     for record in live if ids.record_type(record.get("type")) == "pieces" for step in records_script.plan_steps(record).values()]

def doing(entries, milestone, stage):
    build_script = load_script("build.py")
    busy = [entry["title"] for entry in build_script.handoffs(entries) if entry["f"].get("Status") in build_script.OPEN and ids.same(entry["f"].get("Brief") or "", milestone["f"].get("Brief") or "")]
    return ("the draft" if stage == "happy-path" else f"the {stage} pass") + (f": {', '.join(busy)}" if busy else "")

def item_mark(log, item, built):
    """("[x]" | "[>]" | "[ ]", what is happening on it) from the log's milestone
    for the item, or a record entry that built the plan step."""
    build_script = load_script("build.py")
    if item.step and any(ids.same(item.step, ref) for ref in built): return "[x]", ""
    milestones = [milestone for milestone in build_script.milestones(log.entries) if milestone["f"].get("Status") != "abandoned"
          and (ids.same(milestone["f"].get("Plan") or "", item.step) if item.step else milestone["title"].lower() == item.words.lower())]
    if not milestones: return "[ ]", ""
    view = build_script.milestone_view(log.path, milestones[-1])
    return ("[x]", "") if view.ready else ("[>]", doing(log.entries, milestones[-1], view.stage))

def marks(log, items, repo, canon):
    built = list(load_script("build.py").built_records(log.entries, canon))
    return [(work_item.words, *item_mark(log, work_item, built)) for work_item in items if work_item.repo == repo]

def worktree_progress(log, kind, marked):
    if log.err: return "build log unreadable"
    if marked: return f"{sum(1 for _, mark, _ in marked if mark == '[x]')} of {plural(marked, kind)} done"
    build_script = load_script("build.py")
    try: rows = build_script.progress(log.path, log.entries) if log.entries else []
    except SystemExit: return "build log unreadable"
    done, total = build_script.totals(rows)
    return f"{done} of {total} requirements done" if total else "nothing built yet"

def counts_line(worktree):
    owed, parked = len(backlog_script.owed_followups(worktree)), len(backlog_script.feature_ideas(worktree))
    parts = ([f"owed here: {plural(owed, 'follow-up')}"] if owed else []) + ([f"parked: {plural(parked, 'idea')}"] if parked else [])
    return [f"  {' · '.join(parts)}"] if parts else []

def map_lines(worktree, rows, mine, theirs):
    """Where the work sits across the feature, or [] with nothing to map: no
    steps or pieces for this worktree and no other worktrees."""
    records_script = load_script("records.py")
    try: hub_dir = records_script.hub(worktree)
    except SystemExit: return []
    if not records_script.started(hub_dir): return []
    home, own_repo = this_repo(hub_dir, rows), this_repo(worktree, rows)
    kind, items = work_items(hub_dir, set(rows) | {own_repo, home}, home)
    canon = records_script.resolver(records_script.records(hub_dir))
    here = marks(mine, items, own_repo, canon)
    if not here and not theirs: return []
    lines = [f"{records_script.feature_name(hub_dir) or 'feature'} · {own_repo} ({branch_name(worktree)})"]
    lines += [f"  {marker} {words}" + (f"  <- {note}" if note else "") for words, marker, note in here]
    for log in theirs:
        repo = this_repo(log.path, rows)
        lines.append(f"  {repo} ({branch_name(log.path)}): {worktree_progress(log, kind, marks(log, items, repo, canon))}")
    return lines + counts_line(worktree)

def map_block(lines): return ["```", *lines, "```", ""] if lines else []

def logged_briefs(canon, entries, passes=()):
    return {canon(brief) for brief in [*(entry["f"].get("Brief") or entry["f"].get("Record") for entry in entries), *(entry["f"].get("Piece") for entry in passes)] if brief}

def briefs_in_scope(recs, own_repo, entries, passes):
    named = logged_briefs(load_script("records.py").resolver(recs), entries, passes)
    return [record for record in recs if record.get("type") == "brief" and record.get("status") == "active" and (record.get("repo") in ("", None, own_repo) or record["id"] in named)]

def implementation_view(worktree, rows, out, unreviewed, pass_steps, passes, mine, theirs):
    build_script = load_script("build.py"); records_script = load_script("records.py")
    first, later, elsewhere = build_block(worktree, out, unreviewed, mine, theirs, render=build_script.checklist_lines)
    entries = mine.entries
    own_repo = this_repo(worktree, rows)
    try: hub_dir = records_script.hub(worktree)
    except SystemExit: hub_dir = None
    recs = records_script.records(hub_dir) if hub_dir and records_script.started(hub_dir) else []
    canon = records_script.resolver(recs)
    logged = logged_briefs(canon, entries)
    specs = briefs_in_scope(recs, own_repo, entries, passes)
    accounted = logged.union(*elsewhere.values())
    unlogged_specs = [record for record in specs if record["id"] not in accounted]
    if unlogged_specs:
        if not entries and not any(line.startswith("**Implementation:**") for line in out): out += ["", "**Implementation:** no handoffs logged in this worktree."]
        for record in unlogged_specs:
            _, items = build_script.spec_requirements(hub_dir, record["id"])
            out.append(f"- {record['id']} {short(record.get('title', ''), 60)}: {len(items or {})} requirements, none logged as built")
    builds_elsewhere = not entries and bool(elsewhere)
    try: commits = build_script.branch_commits(worktree) if not builds_elsewhere and not mine.err else []
    except SystemExit as e:
        commits = []; out.append(f"- Commits on the branch: could not be read: {e}")
    unlogged = [(step, subj) for step, subj in commits if not any(build_script.names_commit(entry, step) for entry in entries)]
    if commits:
        out.append(f"- Commits on the branch: {len(commits)}, {len(unlogged)} not in the build log" + (":" if unlogged else "."))
        for sha, subj in unlogged[:5]: out.append(f"  - `{sha[:9]}` {short(subj, 80)}")
        if len(unlogged) > 5: out.append(f"  - and {len(unlogged) - 5} earlier")
    if passes:
        live = [entry for entry in passes if entry["f"].get("Status") in ("open", "ended")]
        live = [entry for entry in live if not (entry["f"].get("Status") == "ended" and entry["f"].get("Note") == "no commits")]
        if live: out.append(f"- Passes in progress: {'; '.join(pass_line(entry) for entry in live)}")
    spec_ids = {record["id"] for record in specs}
    areas = {record.get("area") for record in specs if record.get("area")}
    area_of = {record["id"]: record.get("area") for record in recs}
    settle = []
    for check, questions, settle_first_questions in open_checks(hub_dir, lambda check: set(check["records"]) & spec_ids or {area_of.get(record_id) for record_id in check["records"]} & areas) if hub_dir else []:
        out.append(f"- {OPEN_ITEMS[check['kind']].capitalize()} open in {check['name']}: {len(questions)}" + (f", settle-first: {', '.join(settle_first_questions)}" if settle_first_questions else ""))
        if settle_first_questions: settle.append(f"{check['name']} ({', '.join(settle_first_questions)})")
    for record in specs:
        body = open(record["path"], encoding="utf-8").read()
        open_count = len(brief_open_items(body))
        if open_count: out.append(f"- {record['id']} open items: {open_count}")
    mspecs = {canon(brief) for brief in (milestone["f"].get("Brief") for milestone in build_script.milestones(entries)) if brief}
    pass_steps = [step for step in pass_steps if not any(names_pass(step, entry) and canon(entry["f"].get("Piece") or "") in mspecs for entry in (passes or []))]
    steps = first + pass_steps
    if settle: steps.append(f"Settle the design questions marked settle-first that bear on what is being built: {'; '.join(settle)} (\"walk the design questions\").")
    if unlogged and any(record.get("type") in build_script.BUILDABLE and record.get("status") == "active" for record in recs):
        steps.append(f"Log the {plural(unlogged, 'commit')} already built, each against the requirements it covers or the record it built, so progress is counted: \"log the built work\".")
        later = [step for step in later if not step.startswith("Next handoff")]
    steps += later
    if builds_elsewhere:
        where = ", ".join(os.path.basename(path) for path in elsewhere)
        steps.append(f"The building happens in {where}; its next steps are in a status asked there.")
    elif not entries and not unlogged and unlogged_specs:
        steps.append(f"Start building {unlogged_specs[0]['id']}: cut its requirements into handoffs and send the first (the building skill).")
    return steps

def names_pass(step, entry): return ids.key(entry["id"]) in {ids.key(mention) for mention in ids.mentions(step, ids.PASS)}

def bullets(text):
    out, cur = [], None
    for line in text.splitlines():
        if re.match(r"^[-*] ", line): cur = line[2:].strip(); out.append(cur)
        elif cur is not None and line.startswith("  ") and line.strip(): out[-1] += " " + line.strip()
        elif not line.strip(): cur = None
    return out

def overview_parts(hub_dir):
    """From overview.md: the Plan table's rows, the Open subsections, and each
    area's summary under By area. Older overviews without the Open subsections
    are read for a paragraph about disagreement."""
    path = paths.overview(hub_dir)
    parts = {"plan": [], "gaps": [], "disagreements": [], "areas": {}}
    if not os.path.exists(path): return parts
    text = open(path, encoding="utf-8").read()
    parts["plan"] = [{k.lower(): v for k, v in row.items()} for row in table_rows(section(text, "Plan"))]
    open_text = section(text, "Open")
    if "### Disagreements" in open_text:
        parts["disagreements"] = [chunk for chunk in bullets(section(open_text, "Disagreements", 3)) if chunk.lower() != "none."]
        parts["gaps"] = [bullet for bullet in bullets(section(open_text, "Gaps", 3)) if bullet.lower() != "none."]
    else:
        for match in re.finditer(r"^([^\n-][^\n]*)\n+((?:[-*] .*\n(?:  .*\n)*)+)", open_text, re.M):
            head = match.group(1).lower()
            key = "mixed" if "gap" in head and "disagree" in head else "disagreements" if "disagree" in head else "gaps" if "gap" in head else None
            if key: parts.setdefault(key, []).extend(bullets(match.group(2)))
    by_area_text = section(text, "By area")
    for match in re.finditer(r"^### ([^\n]+)\n(.*?)(?=^### |\Z)", by_area_text, re.S | re.M):
        para = next((chunk.strip() for chunk in re.split(r"\n\s*\n", match.group(2)) if chunk.strip() and not chunk.strip().startswith(("-", "*"))), "")
        parts["areas"][match.group(1).strip().lower()] = re.sub(r"\s+", " ", para)
    return parts

def spec_facts(hub_dir, record, check_list):
    records_script = load_script("records.py")
    body = open(record["path"], encoding="utf-8").read()
    mine = [check for check in check_list if is_design_check(check) and record["id"] in check["records"]]
    settle = [ref for check in mine for ref in settle_refs(check, open_questions(hub_dir, check["name"])[1])]
    base = body_section(body, "Baseline")
    items = len(brief_open_items(body))
    missing = ([] if mine else ["no design check"]) + ([f"{len(settle)} settle-first open"] if settle else []) + ([] if base else ["no Baseline"])
    return {"checks": mine, "settle": settle, "baseline": bool(base), "items": items, "missing": missing}

def area_states(recs):
    """[(area, decisions, design note)] for every area with active records."""
    live = [record for record in recs if record.get("status") == "active"]
    out = []
    for area in sorted({record.get("area", "") for record in live}, key=lambda area: (area != "", area)):
        decs = [record for record in live if record.get("area", "") == area and record.get("type") == "decision"]
        designs = [record for record in live if record.get("area", "") == area and record.get("type") == "design"]
        if designs:
            newest = max(designs, key=lambda record: ids.number(record["id"]))
            later = [record["id"] for record in decs if ids.number(record["id"]) > ids.number(newest["id"])]
            note = f"design {newest['id']}" + (f", older than {plural(later, 'decision')}" if later else ", current")
        else: note = "no design"
        out.append((area or "feature-wide", decs, note))
    return out

def built_without_spec(row):
    match = re.match(r"built\b[\s,:;]*(.*)", row.get("built", ""), re.I)
    return match.group(1).strip(" ()") if match else None

def design_view(worktree, out, logs):
    """Whether the feature is ready to build: readiness per piece, each area's
    decisions and design, open questions by area, and the overview's gaps and
    disagreements. Returns the next steps, design only."""
    records_script = load_script("records.py"); build_script = load_script("build.py")
    hub_dir = records_script.hub(worktree)
    if not records_script.started(hub_dir):
        out += ["", "**Design:** no feature records here or in a hub."]; return ["Start a feature: \"start a feature for <name>\"."]
    recs = records_script.records(hub_dir); check_list = records_script.checks(hub_dir); overview = overview_parts(hub_dir); canon = records_script.resolver(recs)
    specs = {record["id"]: record for record in recs if record.get("type") == "brief" and record.get("status") == "active"}
    built = {}
    for log in logs:
        try:
            for row in build_script.progress(log.path, log.entries):
                built[row.spec] = f"{len(row.built)} of {len(row.items)} built"
        except SystemExit: pass
    steps, settle_all, nospec = [], [], []
    out += ["", "**Readiness:**" + ("" if overview["plan"] else " (no Plan table in the overview; by brief)")]
    named = set()
    for row in overview["plan"]:
        piece = row.get("piece", "?"); sid = canon(next(iter(ids.records_in(row.get("brief") or row.get("spec", ""))), ""))
        record = specs.get(sid)
        built_by = built_without_spec(row)
        if not record and built_by is not None:
            out.append(f"- {piece}: built without a brief" + (f" ({built_by})" if built_by else "")); continue
        if not record:
            out.append(f"- {piece}: no brief"); nospec.append(piece); continue
        named.add(sid); facts = spec_facts(hub_dir, record, check_list)
        word = "ready" if not facts["missing"] else "not ready: " + ", ".join(facts["missing"])
        out.append(f"- {piece} ({sid}): {word}" + (f"; {built[sid]}" if sid in built else "") + (f"; {facts['items']} open items" if facts["items"] else ""))
        settle_all += facts["settle"]
        if "no design check" in facts["missing"]: steps.append(f"Design-check {sid} ({short(record.get('title', ''), 40)}): \"design-check {sid}\".")
        if not facts["baseline"]: steps.append(f"Fill {sid}'s Baseline: the refactor to do first, or \"Clean\" with why.")
    for sid, record in specs.items():
        if sid in named: continue
        facts = spec_facts(hub_dir, record, check_list)
        word = "ready" if not facts["missing"] else "not ready: " + ", ".join(facts["missing"])
        out.append(f"- {sid} {short(record.get('title', ''), 50)}: {word}" + (f"; {built[sid]}" if sid in built else "") + (f"; {facts['items']} open items" if facts["items"] else ""))
        settle_all += facts["settle"]
        if "no design check" in facts["missing"]: steps.append(f"Design-check {sid}: \"design-check {sid}\".")
        if not facts["baseline"]: steps.append(f"Fill {sid}'s Baseline: the refactor to do first, or \"Clean\" with why.")
    if nospec:
        steps.insert(0, f"Write the brief for {nospec[0]}, next in the plan without one" + (f" ({len(nospec) - 1} more after it)." if len(nospec) > 1 else "."))
    out += ["", "**Areas:**"]
    for area, decs, note in area_states(recs):
        out.append(f"- {area}: {plural(decs, 'active decision')}, {note}")
    area_of = {record["id"]: record.get("area") or "feature-wide" for record in recs}
    qlines, other = [], 0
    for check, questions, settle_first_questions in open_checks(hub_dir):
        if is_design_check(check): other += len(questions) - len(settle_first_questions)
        status_of = {record["id"]: record for record in recs}
        gone = [record_id for record_id in check["records"] if status_of.get(record_id, {}).get("status") == "superseded"]
        note = "; on " + ", ".join(f"superseded {record_id} (now {status_of[record_id].get('superseded_by')})" for record_id in gone) if gone else ""
        qlines.append(f"- {area_of.get(check['records'][0], '?') if check['records'] else '?'}: {check['name']}, {len(questions)} open" + (f" (settle-first: {', '.join(settle_first_questions)})" if settle_first_questions else "") + note)
        settle_all += settle_refs(check, settle_first_questions)
    if qlines: out += ["", "**Open questions:**"] + qlines
    mixed = overview.get("mixed", [])
    if overview["gaps"] or overview["disagreements"] or mixed:
        state = re.sub(r"^Overview: \[overview.md\]\(overview.md\), ", "", records_script.overview_line(hub_dir)).rstrip(".")
        out += ["", f"**From the overview** ({state}):"]
        for label, texts in (("gaps", overview["gaps"]), ("disagreements", overview["disagreements"]), ("gaps and disagreements", mixed)):
            if not texts: continue
            out.append(f"- {label}: {len(texts)}")
            if label != "gaps": out += [f"  - {short(text, 110)}" for text in texts[:6]] + ([f"  - and {len(texts) - 6} more"] if len(texts) > 6 else [])
    else:
        out += ["", "- " + re.sub(r"\[overview.md\]\(overview.md\)", "`overview.md`", records_script.overview_line(hub_dir))]
    guidance_rules = records_script.rules(hub_dir)
    if guidance_rules: out += ["", f"**Guidance:** {plural(guidance_rules, 'active rule')}; say \"what guidance have I given\" to list them."]
    parked = backlog_script.feature_ideas(worktree)
    if parked:
        ideas_by_area = {}
        for idea in parked: ideas_by_area.setdefault(idea.get("area") or "feature-wide", []).append(idea["id"])
        out += ["", f"**Parked ideas:** {len(parked)} ({'; '.join(f'{area}: {len(item_ids)}' for area, item_ids in ideas_by_area.items())}); say \"what ideas did we park\" to list them with why and when."]
    settle_all = list(dict.fromkeys(settle_all))
    first = [f"Settle the settle-first design questions: {', '.join(settle_all)} (\"walk the design questions\")."] if settle_all else []
    if overview["disagreements"] or mixed:
        count = len(overview["disagreements"]) + len(mixed)
        first.append(f"Resolve the {count} {'disagreements' if not mixed else 'gaps and disagreements'} the overview lists, each with a new or superseding record, then refresh it.")
    rolls = [suggestion for suggestion in records_script.suggestions(hub_dir) if not suggestion.startswith("The overview")]
    tail = rolls + ([f"Decide or defer the {plural(other, 'other open design question')}."] if other else [])
    if any(suggestion.startswith("The overview") for suggestion in records_script.suggestions(hub_dir)): tail.append("Refresh the overview: \"refresh the overview\".")
    return first + list(dict.fromkeys(steps)) + tail

def area_view(worktree, out, name, logs):
    records_script = load_script("records.py"); build_script = load_script("build.py")
    hub_dir = records_script.hub(worktree); recs = records_script.records(hub_dir); canon = records_script.resolver(recs)
    spec = None
    if ids.kind_of(ids.normalize(name)) == ids.RECORD:
        spec = next((record for record in recs if ids.same(record["id"], ids.normalize(name))), None)
        if not spec: sys.exit(f"{ids.normalize(name)} is not a record of this feature")
        area = spec.get("area", "")
    else:
        area = records_script.slug(name)
        known = sorted({record.get("area") for record in recs if record.get("area")})
        if area not in known and area != "feature-wide": sys.exit(f"no area {name}; the areas are: {', '.join(known) or 'none'}")
        if area == "feature-wide": area = ""
    label = (f"{spec['id']} {spec.get('title', '')}" if spec else "") + (f" (area {area or 'feature-wide'})" if spec else area or "feature-wide")
    out[0] = f"## Where {label} stands\n"
    mine = [record for record in recs if record.get("area", "") == area]
    mine_ids = {record["id"] for record in mine}
    overview = overview_parts(hub_dir)
    summ = overview["areas"].get((area or "feature-wide").lower())
    if summ: out += [summ, ""]
    live = [record for record in mine if record.get("status") == "active"]
    counts_by_type = {record_type: sum(1 for record in live if record.get("type") == record_type) for record_type in ("design", "brief", "plan", "decision")}
    type_counts = ", ".join(plural(counts_by_type[record_type], record_type) for record_type in ("design", "brief", "plan", "decision") if any(record.get("type") == record_type for record in live))
    out.append(f"**Records:** {len(live)} active ({type_counts}), {len(mine) - len(live)} history.")
    for record in records_script.ordered([record for record in live if record.get("type") != "decision"]):
        out.append(f"- {record['id']} {record['type']}: {short(record.get('title', ''), 70)}")
    decs = [record for record in live if record.get("type") == "decision"]
    if decs: out.append(f"- decisions: {', '.join(record['id'] for record in decs)}")
    steps, settle = [], []
    qs_lines = []
    for check, questions, settle_first_questions in open_checks(hub_dir, lambda check: set(check["records"]) & mine_ids):
        qs_lines.append(f"- {check['name']}: {len(questions)} open" + (f" (settle-first: {', '.join(settle_first_questions)})" if settle_first_questions else ""))
        settle += settle_refs(check, settle_first_questions)
    if qs_lines: out += ["", "**Open questions:**"] + qs_lines
    disagreements = [text for text in overview["disagreements"] + overview.get("mixed", []) if set(map(canon, ids.records_in(text))) & mine_ids]
    if disagreements: out += ["", f"**Disagreements touching it:** {len(disagreements)}"] + [f"- {short(text, 110)}" for text in disagreements]
    guidance_rules = [(record, rule) for record, rule in records_script.rules(hub_dir, area or None) if (record.get("area") or "") == area]
    if guidance_rules: out += ["", f"**Guidance:** {len(guidance_rules)}"] + [f"- {record['id']}: {short(rule, 110)}" for record, rule in guidance_rules]
    parked = [item for item in backlog_script.feature_ideas(worktree) if (item.get("area") or "") == area]
    if parked: out += ["", f"**Parked ideas:** {len(parked)}"] + [f"- {item['qualified']}: {short(item.get('title', ''), 90)}" + (f" When: {backlog_script.prose(item, 'when')}." if backlog_script.prose(item, "when") else "") for item in parked]
    specs = [spec] if spec else [record for record in live if record.get("type") == "brief"]
    prog, pass_lines = [], []
    for log in logs:
        where = f" ({log.name})" if log.name else ""
        try: rows = [progress_row for progress_row in build_script.progress(log.path, log.entries) if progress_row.spec in {spec_record["id"] for spec_record in specs}]
        except SystemExit: rows = []
        prog += as_bullets(build_script.progress_lines(rows), where)
        for entry in (entry for progress_row in rows for entry in progress_row.handoffs):
            if entry["f"].get("Status") == "stopped": steps.insert(0, f"Answer {entry['id']}'s question{where}: {stopped_question(entry)}")
        pass_entries, _ = read_passes(log.path)
        pass_lines += [f"- {pass_line(entry)}" for entry in pass_entries if canon(entry["f"].get("Piece") or "") in {spec_record["id"] for spec_record in specs} and entry["f"].get("Status") in ("open", "ended", "checked")]
    if specs:
        out += ["", "**Build:**"] + (prog or [f"- {spec_record['id']}: nothing logged as built" for spec_record in specs])
    if pass_lines: out += ["", "**Passes:**"] + pass_lines
    if settle: steps.insert(0, f"Settle {', '.join(settle)} (\"walk the design questions\").")
    if disagreements: steps.append(f"Resolve the {plural(disagreements, 'disagreement')} touching it, each with a new or superseding record.")
    for spec_record in specs:
        facts = spec_facts(hub_dir, spec_record, records_script.checks(hub_dir))
        if "no design check" in facts["missing"]: steps.append(f"Design-check {spec_record['id']}.")
        if not facts["baseline"]: steps.append(f"Fill {spec_record['id']}'s Baseline.")
    if not specs and not spec: steps.append(f"No brief in {area or 'feature-wide'} yet; write one for its first piece when it is ready to build.")
    if decs and not any(record.get("type") == "design" for record in live) and len(decs) >= 3:
        steps.append(f"Roll its {len(decs)} decisions into a design that cites them.")
    return steps

def awaits_posting(row, note):
    return not rf.is_posted(row) or rf.stale_text(row, note)

def post_queue(run, instr, numbers, findings, sections):
    posted, marks, groups = rf.read_posted(run), rf.read_instructions(run), rf.read_groups(run)
    credits = [mid for mid, sec in sections.items() if sec == "credit"]
    return [numbers[mid] for mid in (*findings, *credits)
            if mid in numbers and mid not in groups and stale_findings_script.plain_choice(instr, mid) == "post" and awaits_posting(posted.get(mid, {}), marks.get(mid, {}).get("note", ""))]

def finding_groups(run, status, instr, numbers):
    sections, findings = rf.read_sections(run), stale_findings_script.load_findings(run)
    unmarked, queue, discuss, inprog, new, by_section = {}, [], [], [], [], {}
    appended = rf.read_appended(run)
    post = post_queue(run, instr, numbers, findings, sections)
    for mid in stale_findings_script.unmarked_findings(findings, status, instr, numbers, sections):
        unmarked.setdefault(sections[mid], []).append(numbers[mid])
    for mid in stale_findings_script.open_findings(findings, status, instr, numbers):
        choice, finding_status = stale_findings_script.plain_choice(instr, mid), rf.status_of(status, mid)
        sec = sections.get(mid, "")
        if sec in SECTION_NAMES: by_section.setdefault(sec, []).append(numbers[mid])
        if finding_status == "in-progress": inprog.append(numbers[mid])
        if choice in ("fix", "noted"): queue.append(numbers[mid])
        elif choice == "discuss": discuss.append(numbers[mid])
        if not choice and finding_status == "open" and mid in appended: new.append(numbers[mid])
    return unmarked, queue, discuss, post, inprog, new, by_section

def blockers_view(worktree, out, logs, run):
    records_script = load_script("records.py")
    stopped = [f"- {entry['id']} ({entry['title']}){f' ({log.name})' if log.name else ''}: {stopped_question(entry, 'its question')}"
               for log in logs for entry in log.entries if entry["f"].get("Status") == "stopped"]
    try: hub_dir = records_script.hub(worktree)
    except SystemExit: hub_dir = None
    settle = [(check["name"], settle_refs(check, settle_first_questions)) for check, _, settle_first_questions in (open_checks(hub_dir) if hub_dir else []) if settle_first_questions]
    open_items = backlog_script.owed_followups(worktree)
    hidden = detached(worktree)
    fix = []
    if run:
        status, instr, numbers = stale_findings_script.state(run)
        fix = sorted(finding_groups(run, status, instr, numbers)[6].get("fix", []), key=int)
    steps = []
    if stopped:
        out += ["", "**Handoffs stopped on a question:**"] + stopped
        steps.append(f"Answer the question{plural_s(stopped)} of the stopped handoff{plural_s(stopped)}, record the answer, then resend {them(stopped)}.")
    if settle:
        out += ["", "**Settle-first design questions:**"] + [f"- {name}: {', '.join(questions)}" for name, questions in settle]
        steps.append(f"Settle {', '.join(question for _, questions in settle for question in questions)} (\"walk the design questions\").")
    if hidden: out += ["", DETACHED_NOTE]
    elif open_items:
        out += [""] + followup_lines(open_items, read_seen(worktree))
        steps.append(followups_step(open_items))
    if fix:
        out += ["", f"**Findings to fix before merging:** {len(fix)} ({number_list(fix)})"]
        steps.append(f"Mark the finding{plural_s(fix)} in {SECTION_NAMES['fix']} in `{paths.run_name(worktree, run)}`, then fix {them(fix)}: \"work the queue\".")
    if not steps and not hidden: out += ["", "Nothing blocking."]
    return steps

class Review(NamedTuple):
    status: dict
    instr: dict
    numbers: dict
    unreviewed: list
    fixes: int
    staged: list

def since_review(worktree, run, reviewed, head, out, steps):
    unreviewed, counts_fix = [], 0
    if reviewed and subprocess.run(["git", "-C", worktree, "merge-base", "--is-ancestor", reviewed, head]).returncode == 0:
        counts = {"fix": 0, "follow-up": 0, "narrow": 0, "format": 0, "merge": 0}
        for sha, kind, subj in stale_findings_script.classify_since(worktree, run, reviewed, head):
            if kind == "unreviewed": unreviewed.append((sha, subj))
            else: counts[kind] += 1
        total = sum(counts.values()) + len(unreviewed)
        counts_fix = counts["fix"]
        names = {"fix": ("fix", "fixes"), "follow-up": ("follow-up", "follow-ups"), "narrow": ("covered by a narrow review", "covered by narrow reviews"),
                 "format": ("formatting only", "formatting only"), "merge": ("merge", "merges")}
        parts = [f"{count} {names[kind][count != 1]}" for kind, count in counts.items() if count]
        out.append(f"**Since the review:** {total} commits ({', '.join(parts + ([f'{len(unreviewed)} not reviewed'] if unreviewed else [])) if total else 'none'}).")
        for sha, subj in unreviewed[-5:]:
            out.append(f"- not reviewed: `{sha[:9]}` {short(subj, 80)}")
        if len(unreviewed) > 5: out.append(f"- and {len(unreviewed) - 5} earlier")
    elif reviewed:
        out.append(f"**Since the review:** the reviewed commit `{reviewed[:9]}` is not an ancestor of HEAD (rebased?); a full review is needed.")
        steps.append("The branch was rebased since the review: run `/clerk-dev:review --full`.")
    return unreviewed, counts_fix

def unbuilt(worktree):
    """True when the branch adds nothing to main: no commits past the remote
    main, or a HEAD the local main already holds, as when origin is unfetched."""
    try:
        if not load_script("build.py").branch_commits(worktree): return True
        main = backlog_script.main_of(backlog_script.Reader(worktree).own)
    except SystemExit: return False
    return subprocess.run(["git", "-C", worktree, "merge-base", "--is-ancestor", "HEAD", main], capture_output=True).returncode == 0

def review_section(worktree, run, head, out):
    steps = []
    status = instr = numbers = {}
    reviewed = ""
    if run:
        target = rf.read_target(run)
        reviewed = target.head
        status, instr, numbers = stale_findings_script.state(run)
        when = datetime.datetime.fromtimestamp(os.path.getmtime(os.path.join(run, "report.md"))).strftime("%Y-%m-%d %H:%M") \
            if os.path.exists(os.path.join(run, "report.md")) else "not finished"
        out.append(f"**Review:** `{paths.run_name(worktree, run)}` of {target.target or '?'}, reviewed up to `{reviewed[:9]}`, report from {when}.")
    elif not unbuilt(worktree):
        out.append("**Review:** none yet in this worktree.")
        steps.append("Run a review: `/clerk-dev:review` (or \"review the branch\").")
    feature = os.path.realpath(paths.latest(worktree, feature=True))
    if os.path.exists(os.path.join(feature, "report.md")):
        out.append(f"**Feature review:** `{paths.run_name(worktree, feature, feature=True)}` (the cross-repository check).")
    unreviewed, counts_fix = since_review(worktree, run, reviewed, head, out, steps)
    staged = git(worktree, "diff", "--cached", "--name-only").splitlines()
    unstaged = git(worktree, "diff", "--name-only").splitlines()
    if staged or unstaged:
        out.append(f"**Working tree:** {len(staged)} files staged, {len(unstaged)} with unstaged changes.")
    return Review(status, instr, numbers, unreviewed, counts_fix, staged), steps

def followups_here(worktree, reader, own, mark, out):
    if detached(worktree):
        out.append(DETACHED_NOTE); return []
    items = backlog_script.owed_followups(worktree, include_closed=True)
    open_items = list(filter(backlog_script.is_open, items))
    if open_items:
        out += followup_lines(open_items, read_seen(worktree))
    else:
        out.append(f"**Follow-ups owed here:** none open ({len(items)} done)." if items else "**Follow-ups owed here:** none.")
    if own and mark: write_seen(worktree, {reader.own.name: 0, **read_seen(worktree), **highest(open_items)})
    return open_items

def related_followups(worktree, rows):
    own_repo = this_repo(worktree, rows)
    rel = []
    for name, other in related_worktrees(worktree, rows):
        if detached(other):
            rel.append(f"{name} not shown (HEAD is detached)"); continue
        items = backlog_script.owed_followups(other)
        from_me = [followup for followup in items if origin_repo(followup) == own_repo]
        rel.append(f"{name} {len(items)} open" + (f" ({len(from_me)} from {own_repo})" if items else ""))
    return rel

def followups_section(worktree, rows, reader, own, mark, out):
    out.append("")
    open_items = followups_here(worktree, reader, own, mark, out)
    out += deferred_lines(worktree)
    rel = related_followups(worktree, rows)
    if rel: out.append(f"**Follow-ups owed by related worktrees:** {'; '.join(rel)}.")
    return open_items

def pass_step(worktree, entry):
    status = entry["f"].get("Status")
    if status == "open": return f"Finish pass {entry['id']} ({entry['title']}), then \"end the pass\"."
    if status == "ended" and entry["f"].get("Note") != "no commits": return f"Check pass {entry['id']}: \"check the pass\"."
    if status != "checked": return None
    label, left = load_script("passes.py").check_findings(worktree, entry) or ("", 0)
    return f"Triage pass {entry['id']}'s {plural(left, 'open finding')}: \"work the queue {label}\", or `fix N {label}`." if left else None

def passes_section(worktree, out):
    passes, perr = read_passes(worktree)
    if perr:
        out.append(f"**Passes:** the log could not be read: {perr}")
    elif passes:
        more = f"; earlier ones in `{os.path.relpath(paths.passes(worktree), worktree)}`" if len(passes) > 5 else ""
        out.append(f"**Passes:** {len(passes)} ({'; '.join(pass_line(entry) for entry in passes[-5:])}{more}).")
    return passes, [step for step in (pass_step(worktree, entry) for entry in passes) if step]

def findings_section(worktree, run, review, open_items, head, out):
    status, instr, numbers, unreviewed = review.status, review.instr, review.numbers, review.unreviewed
    findings = stale_findings_script.load_findings(run)
    unmarked, queue, discuss, post, inprog, new, _ = finding_groups(run, status, instr, numbers)
    try:
        _, moved = stale_findings_script.candidates(run, worktree)
    except SystemExit:
        moved = []
    numbered = sum(1 for mid in findings if mid in numbers)
    open_numbered = len(stale_findings_script.open_findings(findings, status, instr, numbers))
    out.append("")
    out.append(f"**Findings:** {numbered} in the report, {numbered - open_numbered} closed (fixed, won't fix, deferred, ignored).")
    for sec, nums in unmarked.items():
        nums.sort(key=int)
        out.append(f"- unmarked in {SECTION_NAMES[sec]}: {len(nums)} ({number_list(nums)})")
    if new:
        new.sort(key=int)
        out.append(f"- new since the first report, unmarked: {len(new)} ({number_list(new)}); `grep -n '\\[new\\]' report.md` finds them")
    if queue: out.append(f"- marked to fix, not yet fixed: {len(queue)}")
    if discuss: out.append(f"- marked to discuss: {len(discuss)}")
    if post: out.append(f"- marked to post, not yet posted or changed since posting: {len(post)} ({number_list(sorted(post, key=int))})")
    if inprog: out.append(f"- fix in progress (partly fixed or tests failed): {', '.join(sorted(inprog, key=int))}")
    if moved: out.append(f"- open findings whose code changed since the review and not yet cross-checked: {len(moved)}")

    first = [followups_step(open_items)] if open_items else []
    steps = []
    if review.staged: steps.append("Review the staged changes before committing: \"review the staged changes\".")
    if unreviewed and len(unreviewed) <= 3:
        cmds = ", ".join(f"`/clerk-dev:review {'HEAD' if sha == head else sha[:9]}`" for sha, _ in unreviewed)
        steps.append(f"Review the unreviewed commit{plural_s(unreviewed)}, each added to this review: {cmds}.")
    elif unreviewed:
        steps.append(f"Review the {len(unreviewed)} unreviewed commits with an incremental review of the branch: \"re-review the branch\".")
    if moved: steps.append(f"Cross-check the finding{plural_s(moved)} whose code moved ({len(moved)}): \"cross-check the findings\".")
    n_unmarked = sum(len(group) for group in unmarked.values())
    if n_unmarked: steps.append(f"Mark the unmarked finding{plural_s(n_unmarked)} ({n_unmarked}) in `{paths.run_name(worktree, run)}`.")
    if queue: steps.append(f"Fix the finding{plural_s(queue)} marked to fix ({len(queue)}): \"work the queue\".")
    if discuss: steps.append(f"Decide the finding{plural_s(discuss)} marked for discussion ({len(discuss)}): \"go through the discussions\".")
    if post: steps.append(f"Post the finding{plural_s(post)} marked to post ({len(post)}): \"post the review\".")
    closable = sorted((numbers[mid] for mid in rf.closable(run) if mid in numbers), key=int)
    if closable: steps.append(f"Close the posted thread{plural_s(closable)} of finding{plural_s(closable)} {number_list(closable)}; see Closing posted threads in the `review` skill.")
    if inprog: steps.append(f"Look at the fixes left in progress: {', '.join(sorted(inprog, key=int))}.")
    # Fixes are rechecked one finding at a time, never re-reviewed as a
    # branch; once triage is done, the final pass reads them all together.
    triage_left = sum(len(group) for group in unmarked.values()) + len(queue) + len(discuss) + len(post) + len(inprog)
    settled = not triage_left and not unreviewed and not open_items and not detached(worktree)
    if review.fixes and settled:
        steps.append(f"Triage is done and {plural(review.fixes, 'fix', form='fixes')} landed since the review: \"do a final review pass\" reads the branch once more at the merge bar.")
    elif settled and load_script("final-report.py").stands(run):
        steps.append(DRAFT_PR_STEP)
    return first, steps

def purpose_lead(worktree):
    purpose, _ = load_script("records.py").branch_notes(worktree)
    lines = [line.strip() for line in (purpose or "").splitlines() if line.strip()]
    builds = [line.split(":", 1)[1].strip() for line in lines if line.startswith("What this branch builds:")]
    lead = builds[0] if builds else next((line for line in lines if not line.startswith("Drafted ")), "")
    return [f"**Purpose:** {short(lead, 160)}", ""] if lead else []

def next_lines(steps, empty=None):
    if steps: return ["", "**Next:**"] + [f"{number}. {step}" for number, step in enumerate(steps, 1)]
    return ["", f"**Next:** {empty}"] if empty else []

def emit_view(worktree, out, strip): emit(worktree, re.sub(r"\n{3,}", "\n\n", "\n".join(out)), strip)

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("worktree", nargs="?", default=".")
    parser.add_argument("--run"); parser.add_argument("--no-mark", action="store_true")
    parser.add_argument("--focus", choices=("all", "design", "implementation", "review", "blockers"), default="all",
                    help="design: readiness to build; implementation: building progress and its next steps only; review: the review only; blockers: what blocks the work")
    parser.add_argument("--area", help="one area, or a brief id for one piece and its area")
    parser.add_argument("--setup", action="store_true", help="only what the worktree is missing for a feature work session")
    parser.add_argument("--map", action="store_true", help="only where the work sits across the feature")
    args = parser.parse_args()
    worktree = git(args.worktree, "rev-parse", "--show-toplevel") or os.path.realpath(args.worktree)
    run = rf.review_run(worktree, args.run)
    branch = branch_name(worktree)
    head = git(worktree, "rev-parse", "HEAD")
    out = []
    fresh = not run and unbuilt(worktree)
    rows = workspace_rows(worktree)
    mine = read_build(worktree)
    strip = "" if args.setup else lifecycle.strip(worktree, args.run)
    if args.map:
        emit(worktree, "\n".join(map_lines(worktree, rows, mine, builder_logs(worktree, rows))), strip)
        return
    gaps = setup_gaps(worktree, rows, mine.entries)
    if args.setup:
        emit(worktree, "\n".join(f"- {gap}" for gap in gaps) if gaps else "Setup: complete."); return
    theirs = builder_logs(worktree, rows)
    lead = {"implementation": "the implementation in ", "design": "the design of "}.get(args.focus, "")
    out.append(f"## What blocks {this_repo(worktree, rows)} ({branch})\n" if args.focus == "blockers" else f"## Where {lead}{this_repo(worktree, rows)} stands ({branch})\n")
    if args.focus == "all" and not args.area: out += map_block(map_lines(worktree, rows, mine, theirs))
    out += setup_lines(gaps)
    if fresh and args.focus == "all": out += purpose_lead(worktree)
    if args.focus == "blockers":
        out += next_lines(blockers_view(worktree, out, [mine] + theirs, run))
        emit_view(worktree, out, strip); return
    if args.focus == "design" or args.area:
        logs = [mine] + theirs
        steps = area_view(worktree, out, args.area, logs) if args.area else design_view(worktree, out, logs)
        out += next_lines(list(dict.fromkeys(steps)), "nothing pending.")
        emit_view(worktree, out, strip); return

    review, steps = review_section(worktree, run, head, out)
    reader = backlog_script.Reader(worktree)
    own = reader.items(reader.own)
    open_items = followups_section(worktree, rows, reader, own, not args.no_mark, out)
    steps += backlog_section(worktree, reader, own, out)
    passes, pass_steps = passes_section(worktree, out)
    notes = next_step_lines(passes, mine.entries)
    if args.focus == "implementation":
        out[:] = [out[0]] + setup_lines(gaps) + [line for line in out[1:] if line.startswith("**Working tree")]
        steps = implementation_view(worktree, rows, out, review.unreviewed, pass_steps, passes, mine, theirs)
        out += notes
        out += next_lines(steps, "nothing pending in the building.")
        emit_view(worktree, out, strip); return
    out += notes
    if args.focus == "all":
        bfirst, blater, _ = build_block(worktree, out, review.unreviewed, mine, theirs)
        first, later = feature_block(worktree, rows, out)
        out += rerouted_lines(worktree)
        steps = bfirst + pass_steps + first + steps + blater + later
    first, later = findings_section(worktree, run, review, open_items, head, out) if run else ([], [])
    out += next_lines(first + steps + later, "start the work the Purpose describes; ask for it, and it goes through building." if fresh else "nothing pending.")
    emit(worktree, "\n".join(out), strip)

if __name__ == "__main__":
    main()
