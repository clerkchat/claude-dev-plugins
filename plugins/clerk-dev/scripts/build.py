#!/usr/bin/env python3
"""Keep a worktree's build log (paths.py build-log) and report
progress against the feature's briefs.

The build log records each handoff, one delegation of implementation work: the
brief requirements it covers, the model and effort it ran at, where it stands,
the commit it landed in, and the questions it stopped on. Requirement status
lives here, not in the briefs: a brief states intent, and "done" is what the
log's landed handoffs say. A requirement is cited as `BRIEF-52.7`: brief record
BRIEF-52, item 7 of its Requirements list. The log is read strictly: a line it
does not recognize stops the script rather than being dropped on the next write.

Usage:
  build.py add WORKTREE "title" --brief BRIEF-52 --reqs 4,5 [--model sonnet] [--effort medium]
  build.py done WORKTREE BUILD-3 --commit SHA [--covered "4:done,5:partial: no retry yet"] [--deviation "..."]
  build.py stop WORKTREE BUILD-3 --question "..."
  build.py resend WORKTREE BUILD-3 [--note "..."] [--model opus] [--effort high]
  build.py abandon WORKTREE BUILD-3 [--note "..."]
  build.py built WORKTREE DEC-27 --commit SHA [--title "..."]     (a decision, a plan step as PLAN-32.4, or a whole brief built by a commit)
  build.py relink WORKTREE                           persist the commits re-found after a rebase, and list entries it could not follow
  build.py relink WORKTREE BUILD-4 --commit SHA      point a done entry at a commit by hand
  build.py records WORKTREE                          the records logged as built, with their commits
  build.py note WORKTREE BUILD-3 "what to do next"  (a handed-off or stopped handoff only; "" clears it)
  build.py drop WORKTREE --brief BRIEF-18 --reqs 17 --why "DEC-24 moved it to BRIEF-23.3"
  build.py list WORKTREE [--open]
  build.py progress WORKTREE [--brief BRIEF-52]
  build.py milestone WORKTREE --step PLAN-8.2 --passes prep,happy-path,security,edge-cases,tests [--required security]
  build.py milestone WORKTREE --brief BRIEF-52 --piece "C core harness" --passes ...     (a log with no plan)
  build.py skip WORKTREE MILE-1 edge-cases --why "..."     (never a required pass)
  build.py milestones WORKTREE
  build.py checklist WORKTREE [--brief BRIEF-52]     progress as a checklist, one line per requirement

Without --covered, `done` marks every requirement of the handoff done. Statuses:
handed-off (sent to a builder), stopped (it stopped on a question),
done (landed in a commit), abandoned, dropped (requirements a later decision
took out of the brief; they leave its count). `built` logs a record entry, done
at once: it covers a decision, a plan step, or a brief with no handoffs in the log,
and carries no requirements; a commit not on this branch is noted and logged anyway. An entry's commit is followed across a rebase by
its Subject, the commit's subject line; `relink` persists that or sets it by hand. `resend` puts a stopped or rejected handoff
back to handed-off and counts the attempt.

Entry format:
  - [ ] BUILD-3. Executor and record
    - Brief: BRIEF-52
    - Requirements: 4 done, 5 partial (no retry yet), 6
    - Model: sonnet medium
    - Status: done
    - Commit: 1a2b3c4
    - Subject: feat: add the executor and record     (the commit's subject, used to re-find it after a rebase)
    - Attempts: 2
    - Question: does TurnContext carry the clock?
    - Deviation: kept the reference's retry count
    - Started: 2026-10-16
    - Note: log it with --covered 4:done once the retry test passes   (the next-step note of an open handoff; status shows it)

  - [x] BUILD-4. Keep a feature's records in the hub worktree     (an entry from `built`: Record in place of Brief and Requirements)
    - Record: DEC-27
    - Status: done
    - Commit: 1a2b3c4
    - Subject: feat: keep a feature's records in the hub worktree
    - Started: 2026-10-16
"""
import argparse, datetime, os, re, sys
from typing import NamedTuple
from records import load_script, plural, record_id, write_atomic
from gitutil import git, git_failure, git_run, remote_main
import ids, paths

HERE = os.path.dirname(os.path.abspath(__file__))
STATES = ("handed-off", "stopped", "done", "abandoned", "dropped")
OPEN = ("handed-off", "stopped")
OLD_STATES = {"briefed": "handed-off"}
OLD_FIELDS = {"Spec": "Brief"}
FIELDS = ("Brief", "Record", "Piece", "Plan", "Requirements", "Passes", "Required", "Model", "Status", "Commit", "Subject", "Attempts", "Question", "Deviation", "Skipped", "Started", "Note")
REPEATABLE = ("Question", "Deviation", "Skipped")
HEADER = """# Build log

Each handoff of implementation work on this branch: the brief requirements it
covers and where it stands. Kept by build.py; it reads this file strictly, so
edit with care.

"""
ENTRY_RE = re.compile(rf"^- \[( |x)\] ({ids.pattern(ids.BUILD, ids.MILESTONE)})\. (.+)$")
FIELD_RE = re.compile(r"^  - (" + "|".join(FIELDS + tuple(OLD_FIELDS)) + r"): ?(.*)$")


class Log(NamedTuple):
    entries: list
    relinked: list
    unlinked: list

def log(worktree):
    entries = read(paths.build_log(worktree))
    return Log(entries, *refind(worktree, entries))

def log_entries(worktree): return log(worktree).entries

def linked(entries): return [entry for entry in entries if entry["f"].get("Status") == "done" and entry["f"].get("Commit")]

def refind(worktree, entries):
    done = linked(entries)
    own = branch_commits(worktree) if done else []
    moved = [entry for entry in done if own and not any(names_commit(entry, sha) for sha, _ in own) and not is_ancestor(worktree, entry["f"]["Commit"])]
    relinked, unlinked = [], []
    for entry in moved:
        hits = [sha for sha, subject in own if entry["f"].get("Subject") and subject == entry["f"]["Subject"]]
        if len(hits) == 1:
            entry["f"].update(commit_fields(worktree, hits[0])); relinked.append(entry["id"])
        else: unlinked.append(entry)
    return relinked, unlinked

def is_ancestor(worktree, sha, descendant="HEAD"):
    return git_run(worktree, "merge-base", "--is-ancestor", sha, descendant).returncode == 0

def unlinked_reason(entry):
    return f"\"{entry['f']['Subject']}\"" if entry["f"].get("Subject") else "no subject to re-find it by"

def off_branch(worktree, full):
    own = branch_commits(worktree)
    if any(sha == full for sha, _ in own): return ""
    if not is_ancestor(worktree, full):
        return "HEAD does not reach it, so status lists the entry as unlinked until HEAD does or it is re-linked" if own else "HEAD does not reach it, and nothing will flag that later"
    base = branch_base(worktree)
    if not base: return ""
    return "it is on the main branch, older than this branch's base" if is_ancestor(worktree, full, base) else "it is a merge commit, which the branch's own commits leave out"

def read(path):
    if not os.path.exists(path): return []
    out, cur = [], None
    with open(path, encoding="utf-8") as f: lines = f.readlines()
    for number, raw in enumerate(lines, 1):
        line = raw.rstrip("\n")
        if not line.strip(): continue
        match = ENTRY_RE.match(line)
        if match:
            cur = blank_entry(match.group(2), match.group(3)); out.append(cur); continue
        if cur is None:
            if line.startswith("#") or not line.startswith((" ", "-")): continue
            sys.exit(f"{path}:{number}: unrecognized line before the first entry: {line!r}")
        match = FIELD_RE.match(line)
        if not match: sys.exit(f"{path}:{number}: unrecognized line in {cur['id']}: {line!r}; fix it by hand, nothing was written")
        name, value = OLD_FIELDS.get(match.group(1), match.group(1)), match.group(2).strip()
        if name in REPEATABLE: cur["multi"][name].append(value)
        else: cur["f"][name] = OLD_STATES.get(value, value) if name == "Status" else value
    return out

def write(path, entries):
    out = [HEADER]
    for entry in entries:
        out.append(f"- [{'x' if entry['f'].get('Status') in ('done', 'abandoned', 'ready') else ' '}] {entry['id']}. {entry['title']}\n")
        for field in FIELDS:
            if field in REPEATABLE: out += [f"  - {field}: {value}\n" for value in entry["multi"][field]]
            elif entry["f"].get(field): out.append(f"  - {field}: {entry['f'][field]}\n")
        out.append("\n")
    write_atomic(path, "".join(out).rstrip("\n") + "\n")

def reqs_of(entry):
    """[(number, state or None, note)] from a Requirements field such as
    "4 done, 5 partial (no retry yet), 6"."""
    out = []
    for part in re.findall(r"\d+(?:\s+\w+)?(?:\s*\([^)]*\))?", entry["f"].get("Requirements", "")):
        match = re.match(r"(\d+)(?:\s+(done|partial))?(?:\s*\(([^)]*)\))?", part)
        if match: out.append((int(match.group(1)), match.group(2), match.group(3) or ""))
    return out

def fmt_reqs(requirements):
    return ", ".join(f"{number}" + (f" {status}" if status else "") + (f" ({note})" if note else "") for number, status, note in requirements)

def next_id(entries, kind):
    return ids.item(kind, ids.next_number([entry["id"] for entry in entries], kind))

def blank_entry(eid, title, **fields):
    return {"id": eid, "title": title, "f": fields, "multi": {field: [] for field in REPEATABLE}}

def new_entry(entries, kind, title, **fields):
    entry = blank_entry(next_id(entries, kind), title, **fields)
    entries.append(entry)
    return entry

def parse_reqs(spec, text):
    own = re.sub(rf"\b{ids.pattern(ids.RECORD)}\.", lambda match: "" if ids.same(match.group(0)[:-1], spec) else match.group(0), text.upper())
    nums = sorted({int(digits) for digits in re.findall(r"\d+", own)})
    if not nums: sys.exit("--reqs names no requirement numbers")
    return nums

def full_sha(worktree, sha):
    full = git(worktree, "rev-parse", "--verify", "-q", sha + "^{commit}")
    if not full: sys.exit(f"{sha} is not a commit here")
    return full

def commit_fields(worktree, sha):
    full = full_sha(worktree, sha)
    return {"Commit": git(worktree, "rev-parse", "--short", full), "Subject": git(worktree, "log", "-1", "--format=%s", full)}

def find(entries, bid):
    bid = ids.complete(bid, ids.BUILD, ids.MILESTONE)
    entry = next((entry for entry in entries if ids.same(entry["id"], bid)), None)
    if not entry: sys.exit(f"{bid} not found")
    return entry

def spec_requirements(hub, spec_id):
    """{number: text} of a spec's top-level numbered Requirements, or None
    when the spec is not found."""
    records_script = load_script("records.py")
    record = next((record for record in records_script.records(hub) if ids.same(record["id"], spec_id)), None)
    if not record: return None, None
    _, body = records_script.parse(record["path"])
    items, cur = {}, None
    for line in records_script.section(body, "Requirements").splitlines():
        match = re.match(r"^(\d+)\.\s+(.*)", line)
        if match: cur = int(match.group(1)); items[cur] = match.group(2).strip()
        elif cur and line.startswith(" ") and line.strip(): items[cur] += " " + line.strip()
    return record, items

def dropped_of(mine):
    return {number: entry for entry in mine if entry["f"].get("Status") == "dropped" for number, _, _ in reqs_of(entry)}

class SpecProgress(NamedTuple):
    spec: str
    record: dict
    items: dict
    state: dict
    handoffs: list
    dropped: dict

    @property
    def done(self): return {number for number, (status, _, _) in self.state.items() if status == "done"}

    @property
    def built(self): return self.done & set(self.items)

    @property
    def title(self): return self.record.get("title", "") if self.record else "(not found in the hub)"

    @property
    def partial(self): return sorted(number for number, (status, _, _) in self.state.items() if status == "partial")

    @property
    def live(self): return [entry for entry in self.handoffs if entry["f"].get("Status") in OPEN]

    @property
    def busy(self):
        """{requirement: the open handoff working on it}."""
        return {number: entry for entry in self.live for number, _, _ in reqs_of(entry)}

    @property
    def not_started(self):
        busy = self.busy
        return [number for number in sorted(self.items) if number not in self.state and number not in busy]

def totals(rows):
    """(requirements built, requirements counted) over rows, each brief counted
    once however many build logs report it."""
    items, built = {}, {}
    for row in rows:
        items[row.spec] = set(row.items)
        built[row.spec] = built.get(row.spec, set()) | row.built
    return sum(map(len, built.values())), sum(map(len, items.values()))

def hub_records(worktree):
    records_script = load_script("records.py")
    return records_script.records(records_script.hub(worktree))

def resolver(worktree): return load_script("records.py").resolver(hub_records(worktree))

def spec_id(worktree, text):
    spec = record_id(hub_records(worktree), text, "brief")
    if ids.kind_of(spec) != ids.RECORD: sys.exit(f"--brief takes a brief record such as BRIEF-52, not {text!r}")
    return spec

def progress(worktree, entries, spec=None):
    records_script = load_script("records.py")
    hub_dir = records_script.hub(worktree)
    entries = handoffs(entries)
    records = records_script.records(hub_dir)
    canon, kinds = records_script.resolver(records), {record["id"]: record.get("type") for record in records}
    tagged = [(spec_of(entry, canon, kinds), entry) for entry in entries]
    specs = [spec_id(worktree, spec)] if spec else sorted({current_spec for current_spec, _ in tagged if current_spec}, key=ids.number)
    out = []
    for current_spec in specs:
        record, texts = spec_requirements(hub_dir, current_spec)
        texts = texts or {}
        mine = [entry for entry_spec, entry in tagged if entry_spec == current_spec]
        gone = dropped_of(mine)
        items = {number: text for number, text in texts.items() if number not in gone}
        out.append(SpecProgress(current_spec, record, items, requirement_states(mine, items), mine, {number: (entry, texts.get(number, "")) for number, entry in gone.items()}))
    return out

def spec_of(entry, canon, kinds):
    record = canon(entry["f"].get("Record", ""))
    spec = entry["f"].get("Brief")
    return canon(spec) if spec else (record if kinds.get(record) == "brief" else None)

def covered(entry, items):
    return [(number, "done", "") for number in items] if entry["f"].get("Record") else reqs_of(entry)

def requirement_states(mine, items):
    state = {}
    for entry in mine:
        if entry["f"].get("Status") != "done": continue
        for number, status, note in covered(entry, items):
            status = status or "done"
            if state.get(number, ("",))[0] != "done": state[number] = (status, note, entry["id"])
    return state

def progress_lines(rows):
    lines = []
    for row in rows:
        spec, total, partial, left = row.spec, len(row.items), row.partial, row.not_started
        head = f"{spec} {row.title}: {len(row.built)} of {total} requirements done" if total else f"{spec} {row.title}: {len(row.done)} requirements done (the brief lists none)"
        if partial: head += f", {len(partial)} partial ({', '.join(ids.ref(spec, number) for number in partial)})"
        if row.dropped: head += f", {len(row.dropped)} dropped"
        lines.append(head)
        in_progress = sorted(row.busy.keys() - row.state.keys())
        if in_progress: lines.append(f"  in progress: {compress(spec, in_progress)}")
        if left: lines.append(f"  not started: {compress(spec, left)}")
        for entry in row.live:
            question = entry["multi"]["Question"][-1] if entry["multi"]["Question"] else ""
            lines.append(f"  {entry['id']} {entry['title']}: {entry['f'].get('Status')}" + (f", on: {question}" if entry["f"].get("Status") == "stopped" and question else ""))
    return lines

def label(text, limit=72):
    """A requirement's text cut to its first clause, for one checklist line."""
    text = re.sub(r"\s+", " ", text).strip()
    spans = []
    hidden = re.sub(r"`[^`]*`", lambda match: spans.append(match.group(0)) or f"\x00{len(spans) - 1}\x00", text)
    match = re.match(r"(.+?)(?:[.;:](?:\s|$)|$)", hidden)
    hidden = match.group(1) if match else hidden
    text = re.sub(r"\x00(\d+)\x00", lambda match: spans[int(match.group(1))], hidden)
    if text.count("(") > text.count(")"): text = text[:text.rfind("(")].rstrip()
    if len(text) <= limit: return text
    cut = text[:limit].rsplit(" ", 1)[0]
    if cut.count("`") % 2: cut = cut[:cut.rfind("`")].rstrip()
    if cut.count("(") > cut.count(")"): cut = cut[:cut.rfind("(")].rstrip()
    return cut.rstrip(",;:(") + "…"

def checklist_lines(rows):
    out = []
    for row in rows:
        items, state, gone, busy = row.items, row.state, row.dropped, row.busy
        out.append(f"{row.spec} {row.title}: {len(row.built)} of {len(items)} done")
        for number in sorted(set(items) | set(gone)):
            if number in gone:
                entry, text = gone[number]
                out.append(f"- [-] {number}. {label(text)} (dropped, {entry['id']}: {entry['f'].get('Note', '')})"); continue
            status, note, built_by = state.get(number, (None, "", None))
            if status == "done": out.append(f"- [x] {number}. {label(items[number])} ({built_by})")
            elif number in busy:
                entry = busy[number]; word = "stopped on a question" if entry["f"].get("Status") == "stopped" else "in progress"
                out.append(f"- [ ] {number}. {label(items[number])} ({word}, {entry['id']})")
            elif status == "partial": out.append(f"- [ ] {number}. {label(items[number])} (partial, {built_by}: {note or 'not finished'})")
            else: out.append(f"- [ ] {number}. {label(items[number])}")
        out.append("")
    return out[:-1] if out else out

def compress(spec, nums):
    runs = []
    for number in nums:
        if runs and number == runs[-1][1] + 1: runs[-1][1] = number
        else: runs.append([number, number])
    return ", ".join(ids.ref(spec, first) if first == last else f"{ids.ref(spec, first)}, {ids.ref(spec, last)}" if last == first + 1 else f"{ids.ref(spec, first)} to {ids.ref(spec, last)}" for first, last in runs)

def step_piece(text):
    text = re.sub(r"^\d+\.\s+", "", text)
    return re.sub(r"\s+", " ", re.split(r"\bDone:", text, maxsplit=1, flags=re.I)[0]).strip(" .;,:")

def step_spec(text):
    match = re.search(rf"\b(?:brief|spec)s? ({ids.pattern(ids.RECORD)})", text)
    return match.group(1) if match else None

def plan_step_of(worktree, ref):
    parsed = ids.read(ref, ids.REF)
    if not parsed: sys.exit(f"--step takes a plan step such as PLAN-8.2, not {ids.normalize(ref)!r}")
    records_script = load_script("records.py")
    record, text = records_script.plan_step(records_script.hub(worktree), ref)
    if not record: sys.exit(f"{parsed.record or parsed.n} is not a plan record in the hub")
    if record.get("status") != "active": sys.exit(f"plan {record['id']} is {record.get('status')}" + (f" (by {record['superseded_by']})" if record.get("superseded_by") else "") + "; use a step of the active plan")
    if text is None: sys.exit(records_script.misplaced_steps(record) or f"plan {record['id']} has no step {parsed.sub}")
    return ids.ref(record["id"], parsed.sub), text

BUILDABLE = ("decision", "plan", "brief")

def buildable(worktree, ref):
    records = hub_records(worktree)
    ref = record_id(records, ref)
    if ids.kind_of(ref) == ids.REF:
        step, text = plan_step_of(worktree, ref)
        return step, None, step_piece(text)
    record = next((record for record in records if ids.same(record["id"], ref)), None)
    if not record: sys.exit(f"{ref} is not a record in the hub")
    ref = record["id"]
    if record.get("status") != "active": sys.exit(f"{ref} is {record.get('status')}" + (f" by {record['superseded_by']}; build that record instead" if record.get("superseded_by") else ""))
    if record.get("type") == "plan": sys.exit(f"{ref} is a plan; log its steps instead, such as {ids.ref(ref, 1)}")
    if record.get("type") not in BUILDABLE: sys.exit(f"{ref} is a {record.get('type')}; built takes a decision, a plan step, or a brief")
    return ref, record, record.get("title", "")

def built_records(entries, canon):
    out = {}
    for entry in handoffs(entries):
        if entry["f"].get("Record") and entry["f"].get("Status") == "done": out.setdefault(canon(entry["f"]["Record"]), []).append(entry)
    return out

def handoffs(entries): return [entry for entry in entries if ids.kind_of(entry["id"]) == ids.BUILD]
def milestones(entries): return [entry for entry in entries if ids.kind_of(entry["id"]) == ids.MILESTONE]

def pass_states(worktree, spec):
    """{focus: latest pass entry} for passes on this spec in the pass log."""
    path = paths.passes(worktree)
    if not os.path.exists(path): return {}
    out = {}
    for entry in load_script("passes.py").read(path):
        piece = entry["f"].get("Piece")
        if piece != spec and not ids.same(piece, spec): continue
        out[entry["title"].split(" on ")[0].strip()] = entry
    return out

class MilestoneView(NamedTuple):
    rows: list
    next: str | None
    ready: bool
    stage: str | None

def milestone_view(worktree, milestone):
    """Rows of (focus, word, required); the next step and the focus of the
    first pass not through, or None for both; and whether it is ready."""
    plan = [name.strip() for name in milestone["f"].get("Passes", "").split(",") if name.strip()]
    req = {name.strip() for name in milestone["f"].get("Required", "").split(",") if name.strip()}
    skipped = {skip.split(":", 1)[0].strip(): skip.split(":", 1)[1].strip() if ":" in skip else "" for skip in milestone["multi"]["Skipped"]}
    states = pass_states(worktree, milestone["f"].get("Brief"))
    rows, waiting = [], []
    for focus in plan:
        entry = states.get(focus)
        if focus in skipped:
            rows.append((focus, f"skipped: {skipped[focus]}", focus in req)); continue
        if not entry or entry["f"].get("Status") == "abandoned":
            rows.append((focus, "not run" if not entry else "abandoned", focus in req))
            waiting.append((focus, f"draft {milestone['title']}: start the happy-path pass and send its handoffs" if focus == "happy-path" else f"run the {focus} pass on {milestone['f'].get('Brief')}" + (" (required)" if focus in req else "")))
            continue
        status = entry["f"].get("Status")
        if status == "open":
            rows.append((focus, f"{entry['id']} open", focus in req))
            waiting.append((focus, f"finish the draft ({entry['id']}), then end it" if focus == "happy-path" else f"finish pass {entry['id']} ({focus}), then end it"))
        elif status == "ended" and entry["f"].get("Note") != "no commits":
            rows.append((focus, f"{entry['id']} ended, not checked", focus in req))
            waiting.append((focus, f"check pass {entry['id']} ({focus})"))
        else:
            word = f"{entry['id']} " + ("no changes" if entry["f"].get("Note") == "no commits" and status == "ended" else "checked")
            label, open_count = (load_script("passes.py").check_findings(worktree, entry) or ("", 0)) if status == "checked" else ("", 0)
            if open_count: word += f", {plural(open_count, 'open finding')}"
            if open_count and focus in req:
                waiting.append((focus, f"triage the {focus} pass's {plural(open_count, 'open finding')} (required): \"work the queue {label}\""))
            rows.append((focus, word, focus in req))
    stage, next_step = waiting[0] if waiting else (None, None)
    return MilestoneView(rows, next_step, not waiting, stage)

def milestone_lines(worktree, entries):
    out, steps = [], []
    for milestone in milestones(entries):
        if milestone["f"].get("Status") == "abandoned": continue
        rows, next_step, ready, _ = milestone_view(worktree, milestone)
        out.append(f"{milestone['id']} {milestone['title']} ({milestone['f'].get('Brief')}): " + ("complete" if ready else "in progress"))
        out.append("  " + "; ".join(f"{focus}{' (required)' if required else ''}: {word}" for focus, word, required in rows))
        if next_step: steps.append(f"{milestone['id']} {milestone['title']}: {next_step}.")
        elif ready: steps.append(f"{milestone['id']} {milestone['title']} is complete: its planned passes ran and required findings are triaged; go on to the plan's next milestone.")
    return out, steps

def main():
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="cmd", required=True)
    add_parser = subparsers.add_parser("add"); add_parser.add_argument("wt"); add_parser.add_argument("title"); add_parser.add_argument("--brief", "--spec", dest="brief", required=True)
    add_parser.add_argument("--reqs", required=True); add_parser.add_argument("--model", default="sonnet"); add_parser.add_argument("--effort", default="medium")
    done_parser = subparsers.add_parser("done"); done_parser.add_argument("wt"); done_parser.add_argument("bid"); done_parser.add_argument("--commit", required=True)
    done_parser.add_argument("--covered"); done_parser.add_argument("--deviation", action="append", default=[])
    stop_parser = subparsers.add_parser("stop"); stop_parser.add_argument("wt"); stop_parser.add_argument("bid"); stop_parser.add_argument("--question", required=True)
    resend_parser = subparsers.add_parser("resend"); resend_parser.add_argument("wt"); resend_parser.add_argument("bid"); resend_parser.add_argument("--note"); resend_parser.add_argument("--model"); resend_parser.add_argument("--effort")
    built_parser = subparsers.add_parser("built"); built_parser.add_argument("wt"); built_parser.add_argument("record"); built_parser.add_argument("--commit", required=True); built_parser.add_argument("--title")
    relink_parser = subparsers.add_parser("relink"); relink_parser.add_argument("wt"); relink_parser.add_argument("bid", nargs="?"); relink_parser.add_argument("--commit")
    records_parser = subparsers.add_parser("records"); records_parser.add_argument("wt")
    drop_parser = subparsers.add_parser("drop"); drop_parser.add_argument("wt"); drop_parser.add_argument("--brief", "--spec", dest="brief", required=True); drop_parser.add_argument("--reqs", required=True); drop_parser.add_argument("--why", required=True)
    abandon_parser = subparsers.add_parser("abandon"); abandon_parser.add_argument("wt"); abandon_parser.add_argument("bid"); abandon_parser.add_argument("--note")
    note_parser = subparsers.add_parser("note"); note_parser.add_argument("wt"); note_parser.add_argument("bid"); note_parser.add_argument("text")
    list_parser = subparsers.add_parser("list"); list_parser.add_argument("wt"); list_parser.add_argument("--open", action="store_true")
    progress_parser = subparsers.add_parser("progress"); progress_parser.add_argument("wt"); progress_parser.add_argument("--brief", "--spec", dest="brief")
    checklist_parser = subparsers.add_parser("checklist"); checklist_parser.add_argument("wt"); checklist_parser.add_argument("--brief", "--spec", dest="brief")
    milestone_parser = subparsers.add_parser("milestone"); milestone_parser.add_argument("wt"); milestone_parser.add_argument("--step"); milestone_parser.add_argument("--brief", "--spec", dest="brief"); milestone_parser.add_argument("--piece")
    milestone_parser.add_argument("--passes", required=True); milestone_parser.add_argument("--required")
    skip_parser = subparsers.add_parser("skip"); skip_parser.add_argument("wt"); skip_parser.add_argument("mid"); skip_parser.add_argument("focus"); skip_parser.add_argument("--why", required=True)
    milestones_parser = subparsers.add_parser("milestones"); milestones_parser.add_argument("wt")
    args = parser.parse_args()
    paths.ensure(args.wt); path = paths.build_log(args.wt); found = log(args.wt); entries = found.entries; today = datetime.date.today().isoformat()

    if args.cmd == "add":
        spec = spec_id(args.wt, args.brief)
        nums = parse_reqs(spec, args.reqs)
        entry = new_entry(entries, ids.BUILD, args.title.rstrip("."), Brief=spec, Requirements=", ".join(map(str, nums)),
                      Model=f"{args.model} {args.effort}", Status="handed-off", Attempts="1", Started=today)
        write(path, entries); print(f"{entry['id']} handed off: {spec} requirements {', '.join(map(str, nums))}")
        return
    if args.cmd == "built":
        ref, record, title = buildable(args.wt, args.record)
        full = full_sha(args.wt, args.commit)
        if record and record.get("type") == "brief":
            has = [entry["id"] for entry in handoffs(entries) if ids.same(entry["f"].get("Brief"), ref) and entry["f"].get("Status") != "abandoned"]
            if has: sys.exit(f"{ref} already has handoffs in the build log ({', '.join(has)}); log its remaining requirements as handoffs instead")
        first = next((entry for entry in built_records(entries, resolver(args.wt)).get(ref, []) if names_commit(entry, full)), None)
        if first: sys.exit(f"{first['id']} already logs {ref} as built in {first['f']['Commit']}")
        entry = new_entry(entries, ids.BUILD, (args.title or title).rstrip("."), Record=ref, Status="done", Started=today, **commit_fields(args.wt, full))
        why = off_branch(args.wt, full)
        write(path, entries); print(f"{entry['id']} built: {ref} in {entry['f']['Commit']}")
        if why: print(f"note: {entry['f']['Commit']} is not on this branch: {why}; logged anyway", file=sys.stderr)
        return
    if args.cmd == "relink":
        if bool(args.bid) != bool(args.commit): sys.exit("give both an entry and --commit to re-link one by hand, or neither to persist the re-found commits")
        if args.bid:
            entry = find(entries, args.bid)
            if entry["f"].get("Status") != "done": sys.exit(f"{entry['id']} is {entry['f'].get('Status') or 'a milestone'}, not done")
            entry["f"].update(commit_fields(args.wt, args.commit))
            write(path, entries); print(f"{entry['id']} re-linked to {entry['f']['Commit']}")
            return
        if found.relinked: write(path, entries); print(f"re-pointed: {', '.join(found.relinked)}")
        for entry in found.unlinked: print(f"unlinked: {entry['id']} {entry['f']['Commit']} {unlinked_reason(entry)}")
        if not found.relinked and not found.unlinked: print("nothing to re-point")
        return
    if args.cmd == "records":
        built = [(ref, entry) for ref, built_entries in built_records(entries, resolver(args.wt)).items() for entry in built_entries]
        print("\n".join(f"{ref} built in {commit_of(entry)} ({entry['id']})" for ref, entry in built) or "no records built directly")
        return
    if args.cmd == "drop":
        spec = spec_id(args.wt, args.brief)
        nums = parse_reqs(spec, args.reqs)
        _, items = spec_requirements(load_script("records.py").hub(args.wt), spec)
        if items is None: sys.exit(f"{spec} not found in the hub")
        unknown = [number for number in nums if number not in items]
        if unknown: sys.exit(f"{spec} has no requirement {', '.join(map(str, unknown))}")
        entry = new_entry(entries, ids.BUILD, f"Drop {compress(spec, nums)}", Brief=spec, Requirements=", ".join(map(str, nums)),
                      Status="dropped", Started=today, Note=args.why)
        write(path, entries); print(f"{entry['id']} dropped: {compress(spec, nums)}")
        return
    if args.cmd == "milestone":
        step, text = plan_step_of(args.wt, args.step) if args.step else (None, "")
        spec, piece = args.brief or step_spec(text), args.piece or step_piece(text)
        if not spec or not piece: sys.exit(f"step {step} names no brief; add --brief" if step else "give --step, or --brief and --piece")
        spec = spec_id(args.wt, spec)
        plan = [name.strip() for name in args.passes.split(",") if name.strip()]
        known = list(catalogue())
        bad = [name for name in plan if known and name not in known]
        if bad: sys.exit(f"not in the pass catalogue: {', '.join(bad)}; known: {', '.join(known)}")
        req = [name.strip() for name in args.required.split(",")] if args.required else [name for name in plan if name == "security"]
        milestone = new_entry(entries, ids.MILESTONE, piece.rstrip("."), Brief=spec, Plan=step, Passes=", ".join(plan), Required=", ".join(req), Started=today)
        write(path, entries); print(f"{milestone['id']} planned" + (f" from {step}" if step else "") + f": {', '.join(plan)}" + (f"; required: {', '.join(req)}" if req else ""))
        return
    if args.cmd == "skip":
        milestone = find(entries, args.mid)
        if args.focus in [name.strip() for name in milestone["f"].get("Required", "").split(",")]: sys.exit(f"{args.focus} is required for {milestone['id']}; it cannot be skipped")
        milestone["multi"]["Skipped"].append(f"{args.focus}: {args.why}"); write(path, entries); print(f"{milestone['id']}: {args.focus} skipped")
        return
    if args.cmd == "checklist":
        print("\n".join(checklist_lines(progress(args.wt, entries, args.brief))) or "no handoffs logged")
        return
    if args.cmd == "milestones":
        lines, steps = milestone_lines(args.wt, entries)
        print("\n".join(lines + [""] + steps) if lines else "no milestones")
        return
    if args.cmd in ("list", "progress"):
        if args.cmd == "list":
            for entry in handoffs(entries):
                status = entry["f"].get("Status")
                if args.open and status in ("done", "abandoned", "dropped"): continue
                what = f"{entry['f']['Record']}; {status}" if entry["f"].get("Record") else f"{entry['f'].get('Brief')}: {entry['f'].get('Requirements')}; {status}; {entry['f'].get('Model')}"
                print(f"{entry['id']} {entry['title']}  [{what}" + (f"; {entry['f']['Commit']}" if entry["f"].get("Commit") else "") + "]")
        else:
            print("\n".join(progress_lines(progress(args.wt, entries, args.brief))) or "no handoffs logged")
        return
    entry = find(entries, args.bid)
    if args.cmd == "done":
        if entry["f"].get("Status") in ("abandoned", "dropped"): sys.exit(f"{entry['id']} is {entry['f']['Status']}")
        commit = commit_fields(args.wt, args.commit)
        planned = {number for number, _, _ in reqs_of(entry)}
        cov = {}
        if args.covered:
            for part in re.split(rf",(?=\s*(?:{ids.pattern(ids.RECORD)}\.)?\d+\s*:)", args.covered):
                match = re.match(rf"\s*(?:{ids.pattern(ids.RECORD)}\.)?(\d+)\s*:\s*(done|partial)\s*(?::\s*(.*))?$", part.strip())
                if not match: sys.exit(f"cannot read {part!r} in --covered; use \"4:done,5:partial: what is missing\"")
                cov[int(match.group(1))] = (match.group(2), (match.group(3) or "").strip())
        requirement_rows = [(number, *cov.get(number, ("done", ""))) for number in sorted(planned | set(cov))]
        entry["f"]["Requirements"] = fmt_reqs(requirement_rows)
        entry["f"].update(commit, Status="done")
        entry["multi"]["Deviation"] += args.deviation
        write(path, entries); print(f"{entry['id']} done in {entry['f']['Commit']}: {entry['f']['Requirements']}")
    elif args.cmd == "stop":
        entry["f"]["Status"] = "stopped"; entry["multi"]["Question"].append(args.question)
        write(path, entries); print(f"{entry['id']} stopped: {args.question}")
    elif args.cmd == "resend":
        if entry["f"].get("Status") in ("done", "abandoned", "dropped"): sys.exit(f"{entry['id']} is {entry['f'].get('Status')}")
        entry["f"]["Status"] = "handed-off"; entry["f"]["Attempts"] = str(int(entry["f"].get("Attempts", "1")) + 1)
        if args.model or args.effort:
            model, effort = (entry["f"].get("Model", "sonnet medium").split() + ["medium"])[:2]
            entry["f"]["Model"] = f"{args.model or model} {args.effort or effort}"
        if args.note: entry["f"]["Note"] = args.note
        write(path, entries); print(f"{entry['id']} handed off again (attempt {entry['f']['Attempts']}, {entry['f']['Model']})")
    elif args.cmd == "note":
        if entry["f"].get("Status") not in OPEN: sys.exit(f"{entry['id']} is {entry['f'].get('Status') or 'a milestone'}, not an open handoff")
        text = " ".join(args.text.split())
        if text: entry["f"]["Note"] = text
        else: entry["f"].pop("Note", None)
        write(path, entries); print(f"{entry['id']} note " + ("set" if text else "cleared"))
    elif args.cmd == "abandon":
        entry["f"]["Status"] = "abandoned"
        if args.note: entry["f"]["Note"] = args.note
        write(path, entries); print(f"{entry['id']} abandoned")

def catalogue():
    path = os.path.join(HERE, "..", "skills", "pass", "passes.md")
    if not os.path.exists(path): return {}
    lenses = {}
    for line in open(path, encoding="utf-8"):
        match = re.match(r"^\|\s*([a-z][a-z-]*)\s*\|([^|]*)\|", line)
        if match and match.group(1) not in ("pass", "category"): lenses[match.group(1)] = [lens.strip() for lens in match.group(2).split(",") if lens.strip()]
    return lenses

def branch_base(worktree):
    """The merge base with the remote main branch, or "" when there is none."""
    git(worktree, "rev-parse", "--git-dir", check=True)
    main = remote_main(worktree)
    if not main or not git(worktree, "rev-parse", "--verify", "-q", "HEAD"): return ""
    args = ("merge-base", "HEAD", main)
    result = git_run(worktree, *args)
    if result.returncode > 1: sys.exit(git_failure(worktree, args, result))
    return result.stdout.strip()

def branch_commits(worktree):
    base = branch_base(worktree)
    if not base: return []
    out = git(worktree, "log", "--no-merges", "--format=%H%x09%s", f"{base}..HEAD", check=True)
    return [(sha, subject.strip()) for sha, _, subject in (line.partition("\t") for line in out.split("\n") if line)]

def merged(worktree): return bool(branch_base(worktree)) and not branch_commits(worktree)

# A branch with no commits past main also reads as merged, so landing needs a sign it had commits: a linked entry.
def landed(worktree, entries): return bool(linked(entries)) and merged(worktree)

def commit_of(entry): return entry["f"].get("Commit") or "no commit logged"

def names_commit(entry, sha):
    return bool(entry["f"].get("Commit")) and sha.startswith(entry["f"]["Commit"])

if __name__ == "__main__": main()
