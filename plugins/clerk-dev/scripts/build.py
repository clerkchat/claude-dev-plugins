#!/usr/bin/env python3
"""Keep a worktree's build log (paths.py build-log) and report
progress against the feature's briefs.

The build log records each handoff, one delegation of implementation work: the
brief requirements it covers, the decisions it follows, the model and effort it
ran at, where it stands, the commit it landed in, and the questions it stopped
on. Requirement status lives here, not in the briefs: a brief states intent,
and "done" is what the log's landed handoffs say. A requirement is cited as
`:feat/x:BRIEF-4tn8v2c.7`: that brief record, item 7 of its Requirements list.
The log is read strictly: a line it does not recognize stops the script rather
than being dropped on the next write. An entry's id is <repo>:<branch>:BUILD-<number> or MILE-<number>
with a random number, and the entries are ordered by their Created time. A
command takes an id as typed: any case, with or without the dash, and a prefix
of the number, at least four characters long, that names one entry or record
(BUILD-9bz3, brief-4tn8.7).

Usage:
  build.py add WORKTREE "title" --brief BRIEF-4tn8 --reqs 4,5 [--decisions DEC-x7qa,DEC-m2k8] [--model sonnet] [--effort medium]
  build.py done WORKTREE BUILD-9bz3 --commit SHA [--covered "4:done,5:partial: no retry yet"] [--deviation "..."]
  build.py stop WORKTREE BUILD-9bz3 --question "..."
  build.py resend WORKTREE BUILD-9bz3 [--note "..."] [--model opus] [--effort high] [--decisions DEC-x7qa,DEC-p4n1]     (--decisions replaces the list)
  build.py abandon WORKTREE BUILD-9bz3 [--note "..."]
  build.py built WORKTREE DEC-x7qa --commit SHA [--title "..."]     (a decision, a plan step as PLAN-k3f9.4, or a whole brief built by a commit)
  build.py relink WORKTREE                           persist the commits re-found after a rebase, and list entries it could not follow
  build.py relink WORKTREE BUILD-9bz3 --commit SHA   point a done entry at a commit by hand
  build.py records WORKTREE                          the records logged as built, with their commits
  build.py note WORKTREE BUILD-9bz3 "what to do next"  (a handed-off or stopped handoff only; "" clears it)
  build.py drop WORKTREE --brief BRIEF-4tn8 --reqs 17 --why "DEC-x7qa moved it to another brief"
  build.py list WORKTREE [--open] [--decision DEC-x7qa]     (--decision: only the handoffs whose Decisions cite it)
  build.py progress WORKTREE [--brief BRIEF-4tn8]
  build.py milestone WORKTREE --step PLAN-k3f9.2 --passes prep,happy-path,security,edge-cases,tests [--required security]
  build.py milestone WORKTREE --brief BRIEF-4tn8 --piece "C core harness" --passes ...     (a log with no plan)
  build.py skip WORKTREE MILE-3hd8 edge-cases --why "..."     (never a required pass)
  build.py milestones WORKTREE
  build.py range WORKTREE MILE-3hd8     the milestone's commits, as <start>..HEAD
  build.py subsumption WORKTREE MILE-3hd8 --kept 2 --removed 1 --simplified 0     (the milestone's subsumption review, once its verdicts are built)
  build.py subsumption WORKTREE a1b2c3d..HEAD --kept 0 --removed 1 --simplified 0     (a subsumption review over review fixes; records the range's end)
  build.py keep WORKTREE MILE-3hd8 "retry guard at src/job.py:40" --why "convergence test failed"     (a defense the review kept; a1b2c3d..HEAD for one over review fixes)
  build.py kept WORKTREE MILE-3hd8     the defenses the review kept, with their reasons, for a run of it to read
  build.py checklist WORKTREE [--brief BRIEF-4tn8]     progress as a checklist, one line per requirement

Without --covered, `done` marks every requirement of the handoff done. Statuses:
handed-off (sent to a builder), stopped (it stopped on a question),
done (landed in a commit), abandoned, dropped (requirements a later decision
took out of the brief; they leave its count). `built` logs a record entry, done
at once: it covers a decision, a plan step, or a brief with no handoffs in the log,
and carries no requirements; a commit not on this branch is noted and logged anyway. An entry's commit is followed across a rebase by
its Subject, the commit's subject line; `relink` persists that or sets it by hand. `resend` puts a stopped or rejected handoff
back to handed-off and counts the attempt.

Entry format:
  - [ ] api:feat/x:BUILD-9bz3e1w. Executor and record
    - Brief: :feat/x:BRIEF-4tn8v2c
    - Requirements: 4 done, 5 partial (no retry yet), 6
    - Decisions: :feat/x:DEC-x7qa4tn, :feat/x:DEC-m2k8p0c     (the decisions its prompt cites)
    - Model: sonnet medium
    - Status: done
    - Commit: 1a2b3c4
    - Subject: feat: add the executor and record     (the commit's subject, used to re-find it after a rebase)
    - Attempts: 2
    - Question: does TurnContext carry the clock?
    - Deviation: kept the reference's retry count
    - Created: 2026-12-01T14:32:05.123Z
    - Started: 2026-12-01
    - Note: log it with --covered 4:done once the retry test passes   (the next-step note of an open handoff; status shows it)

  - [x] api:feat/x:BUILD-2c5t0nr. Keep a feature's records in the hub worktree     (an entry from `built`: Record in place of Brief and Requirements)
    - Record: :feat/x:DEC-x7qa4tn
    - Status: done
    - Commit: 1a2b3c4
    - Subject: feat: keep a feature's records in the hub worktree
    - Created: 2026-12-01T14:40:11.004Z
    - Started: 2026-12-01

  - [ ] api:feat/x:MILE-3hd8k2w. Export job     (an entry from `milestone`)
    - Brief: :feat/x:BRIEF-4tn8v2c
    - Plan: :feat/x:PLAN-k3f9a1b.2
    - Passes: prep, happy-path, security, tests
    - Required: security
    - Start: 1a2b3c4     (HEAD when it was planned; an entry without one predates the subsumption review and is not asked for it)
    - Skipped: prep: nothing to reshape
    - Kept: retry guard at src/job.py:40: convergence test failed
    - Subsumption: 2 kept, 1 removed, 0 simplified
    - Created: 2026-12-01T15:02:44.310Z
    - Started: 2026-12-01

  - [ ] api:feat/x:BUILD-7tq2m4d. Subsumption review of review fixes     (an entry from `keep` or `subsumption` given a range; its Start sets it apart from a handoff)
    - Start: a1b2c3d     (the start of the range, a review's reviewed head or the End of the last such review)
    - End: e4f5a6b     (HEAD when its result was recorded)
    - Kept: ...
    - Subsumption: 0 kept, 1 removed, 0 simplified
    - Created: 2026-12-03T10:12:40.501Z
    - Started: 2026-12-03

Test growth is net test lines over net code lines from a milestone's Start to
HEAD, or over the commits a review run labels as fixes after its reviewed head
or the End of the last subsumption review over review fixes, leaving out the
files measure-patch.py's default exclusions drop. A file is a test file by the
`tests` row of the review's routing.md.
"""

import argparse, datetime, fnmatch, os, re, sys
from atomic_files import read_text, write_atomic
from typing import NamedTuple
from loading import load_script
from markdown_text import comma_list, parse, plural, section, table_rows
from record_files import entry_with_id, find_entry, ids_of, next_id, read_ledger
from branch_notes import branch_base
from gitutil import git, is_ancestor
import branch_notes, ids, pass_ledger, paths, record_files

measure_patch = load_script("measure-patch.py")

HERE = os.path.dirname(os.path.abspath(__file__))
STATES = ("handed-off", "stopped", "done", "abandoned", "dropped")
OPEN = ("handed-off", "stopped")
OLD_STATES = {"briefed": "handed-off"}
OLD_FIELDS = {"Spec": "Brief"}
FIELDS = (
    "Brief",
    "Record",
    "Piece",
    "Plan",
    "Requirements",
    "Decisions",
    "Passes",
    "Required",
    "Start",
    "End",
    "Model",
    "Status",
    "Commit",
    "Subject",
    "Attempts",
    "Question",
    "Deviation",
    "Skipped",
    "Kept",
    "Subsumption",
    "Created",
    "Started",
    "Note",
)
REPEATABLE = ("Question", "Deviation", "Skipped", "Kept")
SUBSUMPTION = "subsumption review"
SUBSUMPTION_GROWTH = 2.5
SUBSUMPTION_TEST_LINES = 200
FIX_REVIEW_TITLE = "Subsumption review of review fixes"
DIFF_FLAGS = ("--no-color", "--no-ext-diff", "--src-prefix=a/", "--dst-prefix=b/")
NEW_KIND = {"add": ids.BUILD, "built": ids.BUILD, "drop": ids.BUILD, "milestone": ids.MILE}
HEADER = """# Build log

Each handoff of implementation work on this branch: the brief requirements it
covers and where it stands. Kept by build.py; it reads this file strictly, so
edit with care.

"""
ENTRY_RE = re.compile(rf"^- \[( |x)\] ({ids.pattern(ids.BUILD, ids.MILE)})\. (.+)$")
FIELD_RE = re.compile(r"^  - (" + "|".join(FIELDS + tuple(OLD_FIELDS)) + r"): ?(.*)$")


class Log(NamedTuple):
    entries: list
    relinked: list
    unlinked: list


def log(worktree):
    entries = read(paths.build_log(worktree))
    return Log(entries, *refind(worktree, entries))


def log_entries(worktree):
    return log(worktree).entries


def linked(entries):
    return [entry for entry in entries if entry["f"].get("Status") == "done" and entry["f"].get("Commit")]


def refind(worktree, entries):
    done = linked(entries)
    own = branch_commits(worktree) if done else []
    moved = [entry for entry in done if own and not any(names_commit(entry, sha) for sha, _ in own) and not is_ancestor(worktree, entry["f"]["Commit"])]
    relinked, unlinked = [], []
    for entry in moved:
        hits = [sha for sha, subject in own if entry["f"].get("Subject") and subject == entry["f"]["Subject"]]
        if len(hits) == 1:
            entry["f"].update(commit_fields(worktree, hits[0]))
            relinked.append(entry["id"])
        else:
            unlinked.append(entry)
    return relinked, unlinked


def unlinked_reason(entry):
    return f'"{entry["f"]["Subject"]}"' if entry["f"].get("Subject") else "no subject to re-find it by"


def off_branch(worktree, full):
    found = branch_notes.resolve_base(worktree)
    own = commits_since(worktree, found.commit)
    if any(sha == full for sha, _ in own):
        return ""
    if not is_ancestor(worktree, full):
        return (
            "HEAD does not reach it, so status lists the entry as unlinked until HEAD does or it is re-linked"
            if own
            else "HEAD does not reach it, and nothing will flag that later"
        )
    if not found.commit:
        return ""
    if not is_ancestor(worktree, full, found.commit):
        return "it is a merge commit, which the branch's own commits leave out"
    return f"it is on {found.stacked_on or 'the main branch'}, older than this branch's base"


def read_field(entry, line):
    match = FIELD_RE.match(line)
    if not match:
        return False
    name, value = OLD_FIELDS.get(match.group(1), match.group(1)), match.group(2).strip()
    if name in REPEATABLE:
        entry["multi"][name].append(value)
    else:
        entry["f"][name] = OLD_STATES.get(value, value) if name == "Status" else value
    return True


def read(path):
    return read_ledger(path, ENTRY_RE, lambda match: blank_entry(match.group(2), match.group(3)), read_field)


def write(path, entries):
    out = [HEADER]
    for entry in entries:
        out.append(f"- [{'x' if entry['f'].get('Status') in ('done', 'abandoned', 'ready') else ' '}] {entry['id']}. {entry['title']}\n")
        for field in FIELDS:
            if field in REPEATABLE:
                out += [f"  - {field}: {value}\n" for value in entry["multi"][field]]
            elif entry["f"].get(field):
                out.append(f"  - {field}: {entry['f'][field]}\n")
        out.append("\n")
    write_atomic(path, "".join(out).rstrip("\n") + "\n")


def reqs_of(entry):
    """[(number, state or None, note)] from a Requirements field such as
    "4 done, 5 partial (no retry yet), 6"."""
    out = []
    for part in re.findall(r"\d+(?:\s+\w+)?(?:\s*\([^)]*\))?", entry["f"].get("Requirements", "")):
        match = re.match(r"(\d+)(?:\s+(done|partial))?(?:\s*\(([^)]*)\))?", part)
        if match:
            out.append((int(match.group(1)), match.group(2), match.group(3) or ""))
    return out


def fmt_reqs(requirements):
    return ", ".join(f"{number}" + (f" {status}" if status else "") + (f" ({note})" if note else "") for number, status, note in requirements)


def blank_entry(eid, title, **fields):
    return {"id": eid, "title": title, "f": fields, "multi": {field: [] for field in REPEATABLE}}


def new_entry(entries, eid, title, **fields):
    entry = blank_entry(eid, title, **fields, Created=ids.created(), Started=datetime.date.today().isoformat())
    entries.append(entry)
    return entry


def requirement_number(spec, text):
    """The requirement of the brief spec that text names: its number, or typed
    text for its id. A number is read first, so it is never taken for the start
    of an id's number."""
    if text.isdecimal():
        return int(text)
    named = {ids.step_number(ref) for ref in ids.resolve(text, [spec] if spec else [], ids.BRIEF) if ids.top_level(ref) == spec} - {None}
    if len(named) != 1:
        sys.exit(f"{text!r} is not a requirement of {spec or 'this entry, which has no brief'}; give the requirement's number, such as 4")
    return named.pop()


def parse_reqs(spec, text):
    nums = sorted({requirement_number(spec, part) for part in re.split(r"[,\s]+", text) if part})
    if not nums:
        sys.exit("--reqs names no requirement numbers")
    return nums


COVERED_RE = re.compile(r"(.+?)\s*:\s*(done|partial)\s*(?::\s*(.*))?")


def parse_covered(spec, text):
    """{requirement: (state, note)} from --covered text such as "4:done,5:partial: what is missing"."""
    covered = {}
    for part in re.split(r",(?=\s*(?:[^,\s]*\.)?\d+\s*:\s*(?:done|partial)\b)", text):
        match = COVERED_RE.fullmatch(part.strip())
        if not match:
            sys.exit(f'cannot read {part!r} in --covered; use "4:done,5:partial: what is missing"')
        covered[requirement_number(spec, match.group(1).strip())] = (match.group(2), (match.group(3) or "").strip())
    return covered


def full_sha(worktree, sha):
    full = git(worktree, "rev-parse", "--verify", "-q", sha + "^{commit}")
    if not full:
        sys.exit(f"{sha} is not a commit here")
    return full


def short_sha(worktree, sha):
    return git(worktree, "rev-parse", "--short", sha)


def commit_fields(worktree, sha):
    full = full_sha(worktree, sha)
    return {"Commit": short_sha(worktree, full), "Subject": git(worktree, "log", "-1", "--format=%s", full)}


def find(entries, bid):
    return find_entry(entries, bid, ids.BUILD, ids.MILE)


def spec_requirements(hub, spec_id):
    """{number: text} of a spec's top-level numbered Requirements, or None
    when the spec is not found."""
    record = entry_with_id(record_files.records(hub), spec_id)
    if not record:
        return None, None
    _, body = parse(record["path"])
    items, cur = {}, None
    for line in section(body, "Requirements").splitlines():
        match = re.match(r"^(\d+)\.\s+(.*)", line)
        if match:
            cur = int(match.group(1))
            items[cur] = match.group(2).strip()
        elif cur and line.startswith(" ") and line.strip():
            items[cur] += " " + line.strip()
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
    def done(self):
        return {number for number, (status, _, _) in self.state.items() if status == "done"}

    @property
    def built(self):
        return self.done & set(self.items)

    @property
    def title(self):
        return self.record.get("title", "") if self.record else "(not found in the hub)"

    @property
    def partial(self):
        return sorted(number for number, (status, _, _) in self.state.items() if status == "partial")

    @property
    def live(self):
        return [entry for entry in self.handoffs if entry["f"].get("Status") in OPEN]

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
    return record_files.records(record_files.hub(worktree))


def hub_ids(worktree):
    return ids_of(hub_records(worktree))


def resolve_id(record_list, text, kind):
    return find_entry(record_list, text, kind)["id"]


def inactive_message(ref, record, action):
    return f"{ref} is {record.get('status')}" + (f" by {record['superseded_by']}; {action} that record instead" if record.get("superseded_by") else "")


def active_decision(record_list, text):
    ref = resolve_id(record_list, text, ids.DEC)
    record = entry_with_id(record_list, ref)
    if record.get("status") != "active":
        sys.exit(inactive_message(ref, record, "cite"))
    return ref


def decisions_field(record_list, text):
    return ", ".join(dict.fromkeys(active_decision(record_list, typed) for typed in comma_list(text)))


def progress(worktree, entries, spec=None):
    hub_dir = record_files.hub(worktree)
    entries = handoffs(entries)
    recs = hub_records(worktree)
    types = {record["id"]: record.get("type") for record in recs}
    tagged = [(spec_of(entry, types), entry) for entry in entries]
    specs = (
        [resolve_id(recs, spec, ids.BRIEF)] if spec else sorted({current_spec for current_spec, _ in tagged if current_spec}, key=record_files.ref_order(recs))
    )
    out = []
    for current_spec in specs:
        record, texts = spec_requirements(hub_dir, current_spec)
        texts = texts or {}
        mine = [entry for entry_spec, entry in tagged if entry_spec == current_spec]
        gone = dropped_of(mine)
        items = {number: text for number, text in texts.items() if number not in gone}
        out.append(
            SpecProgress(
                current_spec, record, items, requirement_states(mine, items), mine, {number: (entry, texts.get(number, "")) for number, entry in gone.items()}
            )
        )
    return out


def spec_of(entry, types):
    record = entry["f"].get("Record")
    return entry["f"].get("Brief") or (record if types.get(record) == "brief" else None)


def covered(entry, items):
    return [(number, "done", "") for number in items] if entry["f"].get("Record") else reqs_of(entry)


def requirement_states(mine, items):
    state = {}
    for entry in mine:
        if entry["f"].get("Status") != "done":
            continue
        for number, status, note in covered(entry, items):
            status = status or "done"
            if state.get(number, ("",))[0] != "done":
                state[number] = (status, note, entry["id"])
    return state


def progress_lines(rows):
    lines = []
    for row in rows:
        spec, total, partial, left = row.spec, len(row.items), row.partial, row.not_started
        head = (
            f"{spec} {row.title}: {len(row.built)} of {total} requirements done"
            if total
            else f"{spec} {row.title}: {len(row.done)} requirements done (the brief lists none)"
        )
        if partial:
            head += f", {len(partial)} partial ({', '.join(ids.part(spec, number) for number in partial)})"
        if row.dropped:
            head += f", {len(row.dropped)} dropped"
        lines.append(head)
        in_progress = sorted(row.busy.keys() - row.state.keys())
        if in_progress:
            lines.append(f"  in progress: {compress(spec, in_progress)}")
        if left:
            lines.append(f"  not started: {compress(spec, left)}")
        for entry in row.live:
            question = entry["multi"]["Question"][-1] if entry["multi"]["Question"] else ""
            lines.append(
                f"  {entry['id']} {entry['title']}: {entry['f'].get('Status')}"
                + (f", on: {question}" if entry["f"].get("Status") == "stopped" and question else "")
            )
    return lines


def label(text, limit=72):
    """A requirement's text cut to its first clause, for one checklist line."""
    text = re.sub(r"\s+", " ", text).strip()
    spans = []
    hidden = re.sub(r"`[^`]*`", lambda match: spans.append(match.group(0)) or f"\x00{len(spans) - 1}\x00", text)
    match = re.match(r"(.+?)(?:[.;:](?:\s|$)|$)", hidden)
    hidden = match.group(1) if match else hidden
    text = re.sub(r"\x00(\d+)\x00", lambda match: spans[int(match.group(1))], hidden)
    if text.count("(") > text.count(")"):
        text = text[: text.rfind("(")].rstrip()
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    if cut.count("`") % 2:
        cut = cut[: cut.rfind("`")].rstrip()
    if cut.count("(") > cut.count(")"):
        cut = cut[: cut.rfind("(")].rstrip()
    return cut.rstrip(",;:(") + "…"


def checklist_lines(rows):
    out = []
    for row in rows:
        items, state, gone, busy = row.items, row.state, row.dropped, row.busy
        out.append(f"{row.spec} {row.title}: {len(row.built)} of {len(items)} done")
        for number in sorted(set(items) | set(gone)):
            if number in gone:
                entry, text = gone[number]
                out.append(f"- [-] {number}. {label(text)} (dropped, {entry['id']}: {entry['f'].get('Note', '')})")
                continue
            status, note, built_by = state.get(number, (None, "", None))
            if status == "done":
                out.append(f"- [x] {number}. {label(items[number])} ({built_by})")
            elif number in busy:
                entry = busy[number]
                word = "stopped on a question" if entry["f"].get("Status") == "stopped" else "in progress"
                out.append(f"- [ ] {number}. {label(items[number])} ({word}, {entry['id']})")
            elif status == "partial":
                out.append(f"- [ ] {number}. {label(items[number])} (partial, {built_by}: {note or 'not finished'})")
            else:
                out.append(f"- [ ] {number}. {label(items[number])}")
        out.append("")
    return out[:-1] if out else out


def compress(spec, nums):
    runs = []
    for number in nums:
        if runs and number == runs[-1][1] + 1:
            runs[-1][1] = number
        else:
            runs.append([number, number])
    return ", ".join(
        ids.part(spec, first)
        if first == last
        else f"{ids.part(spec, first)}, {ids.part(spec, last)}"
        if last == first + 1
        else f"{ids.part(spec, first)} to {ids.part(spec, last)}"
        for first, last in runs
    )


def step_piece(text):
    text = re.sub(r"^\d+\.\s+", "", text)
    return re.sub(r"\s+", " ", re.split(r"\bDone:", text, maxsplit=1, flags=re.I)[0]).strip(" .;,:")


def step_spec(text, known):
    return next(
        (ids.top_level(brief) for match in re.finditer(r"\b(?:brief|spec)s? (?=[\w:])(\S+)", text) for brief in ids.cited(match.group(1), known, ids.BRIEF)),
        None,
    )


def plan_step_of(worktree, step):
    """(step, its text) for a canonical id that names a step of an active plan in the hub; exits for any other."""
    record, text = record_files.plan_step(record_files.hub(worktree), step)
    if not record:
        sys.exit(
            f"{ids.top_level(step)} is not a plan record in the hub"
            if ids.step_number(step) is not None
            else f"{step} is not a plan step, which is a plan's id and the step's number, such as PLAN-k3f9.2"
        )
    if record.get("status") != "active":
        sys.exit(
            f"plan {record['id']} is {record.get('status')}"
            + (f" (by {record['superseded_by']})" if record.get("superseded_by") else "")
            + "; use a step of the active plan"
        )
    if text is None:
        sys.exit(record_files.misplaced_steps(record) or f"plan {record['id']} has no step {ids.step_number(step)}")
    return step, text


BUILDABLE = ("decision", "plan", "brief")
BUILDABLE_KINDS = tuple(ids.KIND_OF_TYPE[rtype] for rtype in BUILDABLE)


def buildable(worktree, text):
    record_list = hub_records(worktree)
    ref = ids.only(text, ids_of(record_list), *BUILDABLE_KINDS)
    if ref != ids.top_level(ref):
        step, step_text = plan_step_of(worktree, ref)
        return step, None, step_piece(step_text)
    record = entry_with_id(record_list, ref)
    if not record:
        sys.exit(f"{ref} is not a record in the hub")
    if record.get("status") != "active":
        sys.exit(inactive_message(ref, record, "build"))
    if record.get("type") == "plan":
        sys.exit(f"{ref} is a plan; log its steps instead, such as {ids.part(ref, 1)}")
    return ref, record, record.get("title", "")


def built_records(entries):
    out = {}
    for entry in handoffs(entries):
        if entry["f"].get("Record") and entry["f"].get("Status") == "done":
            out.setdefault(entry["f"]["Record"], []).append(entry)
    return out


def find_milestone(entries, mid):
    entry = find(entries, mid)
    if kind_of(entry) != ids.MILE:
        sys.exit(f"{entry['id']} is a handoff, not a milestone")
    return entry


def kind_of(entry):
    return ids.parse(entry["id"]).kind


def handoffs(entries):
    return [entry for entry in entries if kind_of(entry) == ids.BUILD and not entry["f"].get("Start")]


def fix_reviews(entries):
    return [entry for entry in entries if kind_of(entry) == ids.BUILD and entry["f"].get("Start")]


def fix_range(worktree, target):
    """(start, end) as full commits when target is a range of review fixes, START..END, else None."""
    if ".." not in target:
        return None
    start, end = target.split("..", 1)
    return full_sha(worktree, start), full_sha(worktree, end or "HEAD")


def review_entry(worktree, entries, target, create=True):
    """The entry a subsumption review records on: the milestone target names,
    or for a range of review fixes the entry with its start, added when create
    is set and there is none."""
    fixes = fix_range(worktree, target)
    if not fixes:
        return find_milestone(entries, target)
    entry = next((entry for entry in fix_reviews(entries) if fixes[0].startswith(entry["f"]["Start"])), None)
    if entry or not create:
        return entry
    return new_entry(entries, next_id(worktree, ids.BUILD), FIX_REVIEW_TITLE, Start=short_sha(worktree, fixes[0]))


def milestones(entries):
    return [entry for entry in entries if kind_of(entry) == ids.MILE]


def pass_states(worktree, spec):
    """{focus: latest pass entry} for passes on this spec in the pass log."""
    path = paths.passes(worktree)
    if not os.path.exists(path):
        return {}
    return {entry["title"].split(" on ")[0].strip(): entry for entry in pass_ledger.read(path) if entry["f"].get("Piece") == spec}


class MilestoneView(NamedTuple):
    rows: list
    next: str | None
    ready: bool
    stage: str | None


def milestone_view(worktree, milestone):
    """Rows of (focus, word, required); the next step and its stage, the focus
    of the first pass not through or SUBSUMPTION once every pass is, or None for
    both; and whether it is ready."""
    plan = comma_list(milestone["f"].get("Passes"))
    req = set(comma_list(milestone["f"].get("Required")))
    skipped = {skip.split(":", 1)[0].strip(): skip.split(":", 1)[1].strip() if ":" in skip else "" for skip in milestone["multi"]["Skipped"]}
    states = pass_states(worktree, milestone["f"].get("Brief"))
    rows, waiting = [], []
    for focus in plan:
        entry = states.get(focus)
        if focus in skipped:
            rows.append((focus, f"skipped: {skipped[focus]}", focus in req))
            continue
        if not entry or entry["f"].get("Status") == "abandoned":
            rows.append((focus, "not run" if not entry else "abandoned", focus in req))
            waiting.append(
                (
                    focus,
                    f"draft {milestone['title']}: start the happy-path pass and send its handoffs"
                    if focus == "happy-path"
                    else f"run the {focus} pass on {milestone['f'].get('Brief')}" + (" (required)" if focus in req else ""),
                )
            )
            continue
        status = entry["f"].get("Status")
        if status == "open":
            rows.append((focus, f"{entry['id']} open", focus in req))
            waiting.append(
                (focus, f"finish the draft ({entry['id']}), then end it" if focus == "happy-path" else f"finish pass {entry['id']} ({focus}), then end it")
            )
        elif status == "ended" and entry["f"].get("Note") != "no commits":
            rows.append((focus, f"{entry['id']} ended, not checked", focus in req))
            waiting.append((focus, f"check pass {entry['id']} ({focus})"))
        else:
            word = f"{entry['id']} " + ("no changes" if entry["f"].get("Note") == "no commits" and status == "ended" else "checked")
            label, open_count = (pass_ledger.check_findings(worktree, entry) or ("", 0)) if status == "checked" else ("", 0)
            if open_count:
                word += f", {plural(open_count, 'open finding')}"
            if open_count and focus in req:
                waiting.append((focus, f'triage the {focus} pass\'s {plural(open_count, "open finding")} (required): "work the queue {label}"'))
            rows.append((focus, word, focus in req))
    if milestone["f"].get("Start"):
        rows.append((SUBSUMPTION, milestone["f"].get("Subsumption") or "not run", False))
        if not waiting and not milestone["f"].get("Subsumption"):
            waiting.append((SUBSUMPTION, f"run the {SUBSUMPTION}"))
    stage, next_step = waiting[0] if waiting else (None, None)
    return MilestoneView(rows, next_step, not waiting, stage)


def owes_next_milestone(worktree, milestone, live):
    """Whether the plan has a step after this milestone's that no live milestone covers."""
    step = milestone["f"].get("Plan")
    number = ids.step_number(step) if step else None
    if number is None:
        return False
    plan, _ = record_files.plan_step(record_files.hub(worktree), step)
    if not plan or plan.get("status") != "active":
        return False
    logged = [ids.step_number(other["f"]["Plan"]) for other in live if other["f"].get("Plan") and ids.top_level(other["f"]["Plan"]) == ids.top_level(step)]
    return number == max(other for other in logged if other is not None) and any(later > number for later in record_files.plan_steps(plan))


def range_refusal(worktree, milestone):
    """Why the milestone's commits cannot be named as a range, or None."""
    start = milestone["f"].get("Start")
    if not start:
        return f"{milestone['id']} has no Start: it was planned before milestones recorded the commit they start at; name its range by hand"
    if not is_ancestor(worktree, start):
        return f"{start} of {milestone['id']} is not an ancestor of HEAD; the milestone was rebased, squashed, or amended. Re-anchor it by hand"
    if merged_in_commits(worktree, start):
        return f"{start} of {milestone['id']} is followed by a merge of other commits into the branch, so its range would hold them; name its range by hand"
    return None


def merged_in_commits(worktree, start):
    """Whether a merge after start brought in commits start does not reach."""
    merges = (line.split() for line in git(worktree, "rev-list", "--merges", "--parents", f"{start}..HEAD").splitlines())
    return any(not is_ancestor(worktree, parent, start) for _, _, *others in merges for parent in others)


def test_file_terms():
    """The terms of the `tests` row of routing.md's path heuristics."""
    with open(record_files.ROUTING, encoding="utf-8") as f:
        rows = table_rows(section(f.read(), "Categories and path heuristics"))
    row = next(row for row in rows if row.get("Category") == "`tests`")
    return re.findall(r"`([^`]+)`", row["Heuristic when no repo-context"])


def is_test_file(path, terms):
    return any(fnmatch.fnmatchcase(path, term) or fnmatch.fnmatchcase(path, "*/" + term) if "*" in term else term in path for term in terms)


class Growth(NamedTuple):
    tests: int
    code: int

    def __str__(self):
        ratio = f", {self.tests / self.code:.1f}x" if self.code > 0 else ""
        return f"tests {self.tests:+d}, code {self.code:+d}{ratio}"

    @property
    def calls_for_review(self):
        return self.tests >= SUBSUMPTION_TEST_LINES and (self.code <= 0 or self.tests >= SUBSUMPTION_GROWTH * self.code)


def diff_growth(diff):
    included, _ = measure_patch.classify(measure_patch.measure_diff(diff), measure_patch.DEFAULT_GLOBS)
    terms = test_file_terms()

    def net(tests):
        return sum(file["added"] - file["removed"] for file in included if is_test_file(file["file"], terms) == tests)

    return Growth(net(True), net(False))


def growth(worktree, start):
    """Net test and code lines from start to HEAD."""
    return diff_growth(git(worktree, "diff", *DIFF_FLAGS, f"{start}..HEAD"))


def commits_growth(worktree, commits):
    """Net test and code lines the commits change, each against its parent."""
    return diff_growth(git(worktree, "show", "--format=", *DIFF_FLAGS, *commits)) if commits else Growth(0, 0)


def growth_note(worktree, milestone):
    if range_refusal(worktree, milestone):
        return ""
    grown = growth(worktree, milestone["f"]["Start"])
    return f"; {grown}" if grown.tests or grown.code else ""


def last_fix_review_end(worktree, entries, reviewed):
    """The End of the last recorded subsumption review over review fixes that lies between reviewed and HEAD, or None."""
    ends = [entry["f"]["End"] for entry in fix_reviews(entries) if entry["f"].get("End")]
    return next((end for end in reversed(ends) if is_ancestor(worktree, reviewed, end) and is_ancestor(worktree, end)), None)


def fix_growth_step(worktree, entries, reviewed, fixes):
    """The step that suggests a subsumption review over the fix commits after a
    review's reviewed head, or after the end of the last such review, or None
    below either number."""
    start = last_fix_review_end(worktree, entries, reviewed) or reviewed
    if merged_in_commits(worktree, start):
        return None
    after = set(git(worktree, "rev-list", f"{start}..HEAD").splitlines())
    grown = commits_growth(worktree, [sha for sha in fixes if sha in after])
    if not grown.calls_for_review:
        return None
    start = short_sha(worktree, start)
    return f"Review fixes since {start}: tests grew by {grown.tests} lines and code by {grown.code}; run a {SUBSUMPTION} over {start}..HEAD."


def milestone_lines(worktree, entries):
    out, steps = [], []
    live = [milestone for milestone in milestones(entries) if milestone["f"].get("Status") != "abandoned"]
    for milestone in live:
        rows, next_step, ready, _ = milestone_view(worktree, milestone)
        note = "" if ready else growth_note(worktree, milestone)
        out.append(f"{milestone['id']} {milestone['title']} ({milestone['f'].get('Brief')}{note}): " + ("complete" if ready else "in progress"))
        out.append("  " + "; ".join(f"{focus}{' (required)' if required else ''}: {word}" for focus, word, required in rows))
        if next_step:
            steps.append(f"{milestone['id']} {milestone['title']}: {next_step}.")
        elif ready and owes_next_milestone(worktree, milestone, live):
            steps.append(
                f"{milestone['id']} {milestone['title']} is complete: its planned passes ran and required findings are triaged; go on to the plan's next milestone."
            )
    return out, steps


def main():
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="cmd", required=True)
    add_parser = subparsers.add_parser("add")
    add_parser.add_argument("wt")
    add_parser.add_argument("title")
    add_parser.add_argument("--brief", "--spec", dest="brief", required=True)
    add_parser.add_argument("--reqs", required=True)
    add_parser.add_argument("--decisions")
    add_parser.add_argument("--model", default="sonnet")
    add_parser.add_argument("--effort", default="medium")
    done_parser = subparsers.add_parser("done")
    done_parser.add_argument("wt")
    done_parser.add_argument("bid")
    done_parser.add_argument("--commit", required=True)
    done_parser.add_argument("--covered")
    done_parser.add_argument("--deviation", action="append", default=[])
    stop_parser = subparsers.add_parser("stop")
    stop_parser.add_argument("wt")
    stop_parser.add_argument("bid")
    stop_parser.add_argument("--question", required=True)
    resend_parser = subparsers.add_parser("resend")
    resend_parser.add_argument("wt")
    resend_parser.add_argument("bid")
    resend_parser.add_argument("--note")
    resend_parser.add_argument("--model")
    resend_parser.add_argument("--effort")
    resend_parser.add_argument("--decisions")
    built_parser = subparsers.add_parser("built")
    built_parser.add_argument("wt")
    built_parser.add_argument("record")
    built_parser.add_argument("--commit", required=True)
    built_parser.add_argument("--title")
    relink_parser = subparsers.add_parser("relink")
    relink_parser.add_argument("wt")
    relink_parser.add_argument("bid", nargs="?")
    relink_parser.add_argument("--commit")
    records_parser = subparsers.add_parser("records")
    records_parser.add_argument("wt")
    drop_parser = subparsers.add_parser("drop")
    drop_parser.add_argument("wt")
    drop_parser.add_argument("--brief", "--spec", dest="brief", required=True)
    drop_parser.add_argument("--reqs", required=True)
    drop_parser.add_argument("--why", required=True)
    abandon_parser = subparsers.add_parser("abandon")
    abandon_parser.add_argument("wt")
    abandon_parser.add_argument("bid")
    abandon_parser.add_argument("--note")
    note_parser = subparsers.add_parser("note")
    note_parser.add_argument("wt")
    note_parser.add_argument("bid")
    note_parser.add_argument("text")
    list_parser = subparsers.add_parser("list")
    list_parser.add_argument("wt")
    list_parser.add_argument("--open", action="store_true")
    list_parser.add_argument("--decision")
    progress_parser = subparsers.add_parser("progress")
    progress_parser.add_argument("wt")
    progress_parser.add_argument("--brief", "--spec", dest="brief")
    checklist_parser = subparsers.add_parser("checklist")
    checklist_parser.add_argument("wt")
    checklist_parser.add_argument("--brief", "--spec", dest="brief")
    milestone_parser = subparsers.add_parser("milestone")
    milestone_parser.add_argument("wt")
    milestone_parser.add_argument("--step")
    milestone_parser.add_argument("--brief", "--spec", dest="brief")
    milestone_parser.add_argument("--piece")
    milestone_parser.add_argument("--passes", required=True)
    milestone_parser.add_argument("--required")
    skip_parser = subparsers.add_parser("skip")
    skip_parser.add_argument("wt")
    skip_parser.add_argument("mid")
    skip_parser.add_argument("focus")
    skip_parser.add_argument("--why", required=True)
    milestones_parser = subparsers.add_parser("milestones")
    milestones_parser.add_argument("wt")
    range_parser = subparsers.add_parser("range")
    range_parser.add_argument("wt")
    range_parser.add_argument("mid")
    subsumption_parser = subparsers.add_parser("subsumption")
    subsumption_parser.add_argument("wt")
    subsumption_parser.add_argument("target")
    for verdict in ("kept", "removed", "simplified"):
        subsumption_parser.add_argument(f"--{verdict}", type=int, required=True)
    keep_parser = subparsers.add_parser("keep")
    keep_parser.add_argument("wt")
    keep_parser.add_argument("target")
    keep_parser.add_argument("defense")
    keep_parser.add_argument("--why", required=True)
    kept_parser = subparsers.add_parser("kept")
    kept_parser.add_argument("wt")
    kept_parser.add_argument("target")
    args = parser.parse_args()
    new_id = next_id(args.wt, NEW_KIND[args.cmd]) if args.cmd in NEW_KIND else None
    paths.ensure(args.wt)
    path = paths.build_log(args.wt)
    found = log(args.wt)
    entries = found.entries

    if args.cmd == "add":
        spec = resolve_id(hub_records(args.wt), args.brief, ids.BRIEF)
        nums = parse_reqs(spec, args.reqs)
        entry = new_entry(
            entries,
            new_id,
            args.title.rstrip("."),
            Brief=spec,
            Requirements=", ".join(map(str, nums)),
            Decisions=decisions_field(hub_records(args.wt), args.decisions),
            Model=f"{args.model} {args.effort}",
            Status="handed-off",
            Attempts="1",
        )
        write(path, entries)
        print(f"{entry['id']} handed off: {spec} requirements {', '.join(map(str, nums))}")
        return
    if args.cmd == "built":
        ref, record, title = buildable(args.wt, args.record)
        full = full_sha(args.wt, args.commit)
        if record and record.get("type") == "brief":
            has = [entry["id"] for entry in handoffs(entries) if entry["f"].get("Brief") == ref and entry["f"].get("Status") != "abandoned"]
            if has:
                sys.exit(f"{ref} already has handoffs in the build log ({', '.join(has)}); log its remaining requirements as handoffs instead")
        first = next((entry for entry in built_records(entries).get(ref, []) if names_commit(entry, full)), None)
        if first:
            sys.exit(f"{first['id']} already logs {ref} as built in {first['f']['Commit']}")
        entry = new_entry(entries, new_id, (args.title or title).rstrip("."), Record=ref, Status="done", **commit_fields(args.wt, full))
        why = off_branch(args.wt, full)
        write(path, entries)
        print(f"{entry['id']} built: {ref} in {entry['f']['Commit']}")
        if why:
            print(f"note: {entry['f']['Commit']} is not on this branch: {why}; logged anyway", file=sys.stderr)
        return
    if args.cmd == "relink":
        if bool(args.bid) != bool(args.commit):
            sys.exit("give both an entry and --commit to re-link one by hand, or neither to persist the re-found commits")
        if args.bid:
            entry = find(entries, args.bid)
            if entry["f"].get("Status") != "done":
                sys.exit(f"{entry['id']} is {entry['f'].get('Status') or 'a milestone'}, not done")
            entry["f"].update(commit_fields(args.wt, args.commit))
            write(path, entries)
            print(f"{entry['id']} re-linked to {entry['f']['Commit']}")
            return
        if found.relinked:
            write(path, entries)
            print(f"re-pointed: {', '.join(found.relinked)}")
        for entry in found.unlinked:
            print(f"unlinked: {entry['id']} {entry['f']['Commit']} {unlinked_reason(entry)}")
        if not found.relinked and not found.unlinked:
            print("nothing to re-point")
        return
    if args.cmd == "records":
        built = [(ref, entry) for ref, built_entries in built_records(entries).items() for entry in built_entries]
        print("\n".join(f"{ref} built in {commit_of(entry)} ({entry['id']})" for ref, entry in built) or "no records built directly")
        return
    if args.cmd == "drop":
        spec = resolve_id(hub_records(args.wt), args.brief, ids.BRIEF)
        nums = parse_reqs(spec, args.reqs)
        _, items = spec_requirements(record_files.hub(args.wt), spec)
        if items is None:
            sys.exit(f"{spec} not found in the hub")
        unknown = [number for number in nums if number not in items]
        if unknown:
            sys.exit(f"{spec} has no requirement {', '.join(map(str, unknown))}")
        entry = new_entry(entries, new_id, f"Drop {compress(spec, nums)}", Brief=spec, Requirements=", ".join(map(str, nums)), Status="dropped", Note=args.why)
        write(path, entries)
        print(f"{entry['id']} dropped: {compress(spec, nums)}")
        return
    if args.cmd == "milestone":
        step, text = plan_step_of(args.wt, ids.only(args.step, hub_ids(args.wt), ids.PLAN)) if args.step else (None, "")
        spec, piece = args.brief or step_spec(text, hub_ids(args.wt)), args.piece or step_piece(text)
        if not spec or not piece:
            sys.exit(f"step {step} names no brief; add --brief" if step else "give --step, or --brief and --piece")
        spec = resolve_id(hub_records(args.wt), spec, ids.BRIEF)
        plan = comma_list(args.passes)
        known = list(catalogue())
        bad = [name for name in plan if known and name not in known]
        if bad:
            sys.exit(f"not in the pass catalogue: {', '.join(bad)}; known: {', '.join(known)}")
        req = comma_list(args.required) if args.required else [name for name in plan if name == "security"]
        milestone = new_entry(
            entries,
            new_id,
            piece.rstrip("."),
            Brief=spec,
            Plan=step,
            Passes=", ".join(plan),
            Required=", ".join(req),
            Start=git(args.wt, "rev-parse", "--short", "HEAD", check=True),
        )
        write(path, entries)
        print(f"{milestone['id']} planned" + (f" from {step}" if step else "") + f": {', '.join(plan)}" + (f"; required: {', '.join(req)}" if req else ""))
        return
    if args.cmd == "skip":
        milestone = find(entries, args.mid)
        if args.focus in comma_list(milestone["f"].get("Required")):
            sys.exit(f"{args.focus} is required for {milestone['id']}; it cannot be skipped")
        milestone["multi"]["Skipped"].append(f"{args.focus}: {args.why}")
        write(path, entries)
        print(f"{milestone['id']}: {args.focus} skipped")
        return
    if args.cmd == "range":
        milestone = find_milestone(entries, args.mid)
        why = range_refusal(args.wt, milestone)
        if why:
            sys.exit(why)
        print(f"{milestone['f']['Start']}..HEAD")
        return
    if args.cmd == "subsumption":
        entry = review_entry(args.wt, entries, args.target)
        fixes = fix_range(args.wt, args.target)
        if fixes:
            entry["f"]["End"] = short_sha(args.wt, fixes[1])
        entry["f"]["Subsumption"] = f"{args.kept} kept, {args.removed} removed, {args.simplified} simplified"
        write(path, entries)
        print(f"{entry['id']}: {SUBSUMPTION} recorded: {entry['f']['Subsumption']}")
        return
    if args.cmd == "keep":
        entry = review_entry(args.wt, entries, args.target)
        kept = f"{' '.join(args.defense.split())}: {' '.join(args.why.split())}"
        if kept not in entry["multi"]["Kept"]:
            entry["multi"]["Kept"].append(kept)
        write(path, entries)
        print(f"{entry['id']}: kept {kept}")
        return
    if args.cmd == "kept":
        entry = review_entry(args.wt, entries, args.target, create=False)
        print("\n".join(entry["multi"]["Kept"] if entry else []) or "none kept")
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
            cited = resolve_id(hub_records(args.wt), args.decision, ids.DEC) if args.decision else None
            for entry in handoffs(entries):
                status = entry["f"].get("Status")
                if args.open and status in ("done", "abandoned", "dropped"):
                    continue
                unlogged = cited and not entry["f"].get("Decisions")
                if cited and (status not in OPEN if unlogged else cited not in comma_list(entry["f"].get("Decisions"))):
                    continue
                what = (
                    f"{entry['f']['Record']}; {status}"
                    if entry["f"].get("Record")
                    else f"{entry['f'].get('Brief')}: {entry['f'].get('Requirements')}; {status}; {entry['f'].get('Model')}"
                    + (f"; follows {entry['f']['Decisions']}" if entry["f"].get("Decisions") else "")
                    + ("; decisions not logged" if unlogged else "")
                )
                print(f"{entry['id']} {entry['title']}  [{what}" + (f"; {entry['f']['Commit']}" if entry["f"].get("Commit") else "") + "]")
        else:
            print("\n".join(progress_lines(progress(args.wt, entries, args.brief))) or "no handoffs logged")
        return
    entry = find(entries, args.bid)
    if args.cmd == "done":
        if entry["f"].get("Status") in ("abandoned", "dropped"):
            sys.exit(f"{entry['id']} is {entry['f']['Status']}")
        commit = commit_fields(args.wt, args.commit)
        planned = {number for number, _, _ in reqs_of(entry)}
        cov = parse_covered(entry["f"].get("Brief"), args.covered) if args.covered else {}
        requirement_rows = [(number, *cov.get(number, ("done", ""))) for number in sorted(planned | set(cov))]
        entry["f"]["Requirements"] = fmt_reqs(requirement_rows)
        entry["f"].update(commit, Status="done")
        entry["multi"]["Deviation"] += args.deviation
        write(path, entries)
        print(f"{entry['id']} done in {entry['f']['Commit']}: {entry['f']['Requirements']}")
    elif args.cmd == "stop":
        entry["f"]["Status"] = "stopped"
        entry["multi"]["Question"].append(args.question)
        write(path, entries)
        print(f"{entry['id']} stopped: {args.question}")
    elif args.cmd == "resend":
        if entry["f"].get("Status") in ("done", "abandoned", "dropped"):
            sys.exit(f"{entry['id']} is {entry['f'].get('Status')}")
        entry["f"]["Status"] = "handed-off"
        entry["f"]["Attempts"] = str(int(entry["f"].get("Attempts", "1")) + 1)
        if args.model or args.effort:
            model, effort = (entry["f"].get("Model", "sonnet medium").split() + ["medium"])[:2]
            entry["f"]["Model"] = f"{args.model or model} {args.effort or effort}"
        if args.note:
            entry["f"]["Note"] = args.note
        if args.decisions is not None:
            entry["f"]["Decisions"] = decisions_field(hub_records(args.wt), args.decisions)
        write(path, entries)
        print(f"{entry['id']} handed off again (attempt {entry['f']['Attempts']}, {entry['f']['Model']})")
    elif args.cmd == "note":
        if entry["f"].get("Status") not in OPEN:
            sys.exit(f"{entry['id']} is {entry['f'].get('Status') or 'a milestone'}, not an open handoff")
        text = " ".join(args.text.split())
        if text:
            entry["f"]["Note"] = text
        else:
            entry["f"].pop("Note", None)
        write(path, entries)
        print(f"{entry['id']} note " + ("set" if text else "cleared"))
    elif args.cmd == "abandon":
        entry["f"]["Status"] = "abandoned"
        if args.note:
            entry["f"]["Note"] = args.note
        write(path, entries)
        print(f"{entry['id']} abandoned")


def catalogue():
    path = os.path.join(HERE, "..", "skills", "pass", "passes.md")
    lenses = {}
    for line in read_text(path).split("\n"):
        match = re.match(r"^\|\s*([a-z][a-z-]*)\s*\|([^|]*)\|", line)
        if match and match.group(1) not in ("pass", "category"):
            lenses[match.group(1)] = comma_list(match.group(2))
    return lenses


def commits_since(worktree, start):
    if not start:
        return []
    out = git(worktree, "log", "--no-merges", "--format=%H%x09%s", f"{start}..HEAD", check=True)
    return [(sha, subject.strip()) for sha, _, subject in (line.partition("\t") for line in out.split("\n") if line)]


def branch_commits(worktree):
    return commits_since(worktree, branch_base(worktree))


def merged(worktree):
    start = branch_base(worktree)
    return bool(start) and not commits_since(worktree, start)


# A branch with no commits past main also reads as merged, so landing needs a sign it had commits: a linked entry.
def landed(worktree, entries):
    return bool(linked(entries)) and merged(worktree)


def commit_of(entry):
    return entry["f"].get("Commit") or "no commit logged"


def names_commit(entry, sha):
    return bool(entry["f"].get("Commit")) and sha.startswith(entry["f"]["Commit"])


if __name__ == "__main__":
    main()
