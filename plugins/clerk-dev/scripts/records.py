#!/usr/bin/env python3
"""Manage a feature's records, kept in the hub worktree's ledger (paths.py feature-dir).

A feature's records are point-in-time documents: brainstorms, designs,
decisions, pieces, plans, and briefs. Each is one Markdown file under
records/ with YAML-like frontmatter, numbered on one sequence (STORM-1,
DESIGN-2, DEC-3, ...) so any record can be cited by id. A record is written
once; afterwards only its status changes, and a revision is a new record that
supersedes it. The ledger's feature.md (paths.py feature-meta) holds the
feature's name and summary; after every change this script rewrites the
top-level feature.md (paths.py feature-md), the current records in one file.

A record may carry an area, a short name for the part of the problem it is
about (auth, delivery). There is no list of areas: they are whatever the records
use, and feature.md groups records by them. The area is a label, not content, so
it can be changed at any time (tag, rename-area).

The hub is the worktree that holds the records: the worktree named on the
`Hub:` line of the workspace manifest (paths.py workspace), or else this worktree.

Usage:
  records.py hub WORKTREE
  records.py start WORKTREE "Feature name" [--summary "..."]
  records.py new WORKTREE TYPE "title" [--area A] [--repo R] [--from DEC-2,BRIEF-4] [--supersedes DEC-3]
  records.py list WORKTREE [--type T] [--active] [--repo R] [--area A | --area -]
  records.py areas WORKTREE
  records.py tag WORKTREE DEC-7 [--area A]    (no --area: feature-wide)
  records.py rename-area WORKTREE OLD NEW
  records.py path WORKTREE DEC-7
  records.py discard WORKTREE DEC-7 [--note "..."]
  records.py reactivate WORKTREE DEC-7
  records.py index WORKTREE             rewrite feature.md
  records.py digest WORKTREE            what an overview is written from
  records.py stamp-overview WORKTREE    after writing overview.md
  records.py overview-status WORKTREE
  records.py suggest WORKTREE           roll-up designs, plans, stale overview
  records.py names WORKTREE PLAN-31 S C BRIEF-52.19 BUILD-15 ...   a short name for each id or code
  records.py guidance WORKTREE [--area A | --for BRIEF-33|BRIEF-33.4|BRIEF-18-1.Q-6] [--context REVIEW-CONTEXT.md] [--out FILE]
                                        branch scope, branch guidance, the feature's active guidance, and the repository's Known noise

Record frontmatter:
  ---
  id: DEC-7
  type: decision
  title: Poll export status instead of pushing it over the websocket
  date: 2026-10-16
  repo: api
  area: delivery
  status: active
  from: DEC-2, BRIEF-5
  supersedes: DEC-3
  ---
"""
import argparse, datetime, importlib.util, json, os, re, sys, tempfile, time
from typing import NamedTuple
import old_ids as ids
import config, paths
from markdown_text import LIST_RE, body_section, headings, section, table_cells, table_rows

TYPES = ids.RECORD_TYPES
STATUSES = ("active", "superseded", "discarded")
FIELDS = ("id", "type", "title", "date", "repo", "area", "status", "from", "supersedes", "superseded_by", "note")
CITING = ("from", "supersedes", "superseded_by")
NO_RECORDS = "none"

def workspace(worktree):
    """(hub worktree or None, {repo: worktree}) from the workspace manifest."""
    path = paths.workspace(worktree)
    if not os.path.exists(path): return None, {}
    text = open(path, encoding="utf-8").read()
    repos = {row["Repo"]: row.get("Worktree", "") for row in table_rows(text) if row.get("Repo")}
    match = re.search(r"^Hub:\s*(\S+)", text, re.M)
    hub = None
    if match: hub = repos.get(match.group(1), match.group(1))
    return hub, repos

def workspace_rows(worktree):
    return {name: os.path.realpath(os.path.expanduser(path)) for name, path in workspace(worktree)[1].items()}

def row_named(rows, worktree):
    real = os.path.realpath(worktree)
    return next((name for name, path in rows.items() if path == real), None)

def count_of(amount): return amount if isinstance(amount, int) else len(amount)

def plural_s(amount):
    return "" if count_of(amount) == 1 else "s"

def plural(amount, word, say=str, form=None):
    """'3 words' for a count or a sized value; form is the irregular plural."""
    count = count_of(amount)
    return f"{say(count)} {word if count == 1 else form or word + 's'}"

def age(seconds):
    if seconds < 3600: return f"{int(seconds // 60)} minutes ago"
    if seconds < 2 * 86400: return f"{int(seconds // 3600)} hours ago"
    return f"{int(seconds // 86400)} days ago"

def last_fetch(common):
    fetch_head = os.path.join(common, "FETCH_HEAD")
    if not os.path.exists(fetch_head): return None
    mtime = os.path.getmtime(fetch_head)
    return datetime.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M"), age(time.time() - mtime)

PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))

def plugin_version():
    try:
        with open(os.path.join(PLUGIN_ROOT, ".claude-plugin", "plugin.json"), encoding="utf-8") as f: return json.load(f)["version"]
    except Exception: return None

def write_atomic(path, text):
    path = os.path.abspath(path)
    file_descriptor, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=f".{os.path.basename(path)}.")
    with os.fdopen(file_descriptor, "w", encoding="utf-8") as f: f.write(text)
    os.replace(tmp, path)

def hub(worktree):
    hub_dir, _ = workspace(worktree)
    if hub_dir and not os.path.isdir(hub_dir): sys.exit(f"hub worktree {hub_dir} (from {paths.workspace(worktree)}) does not exist")
    return os.path.abspath(hub_dir or worktree)

def started(hub_dir): return os.path.exists(paths.feature_meta(hub_dir))

def feature_name(hub):
    with open(paths.feature_meta(hub), encoding="utf-8") as f: first = f.readline()
    return (first.strip().split(":", 1) + [""])[1].strip()

def feature_summary(hub):
    with open(paths.feature_meta(hub), encoding="utf-8") as f: return body_section(f.read(), "Summary")

def parse(path):
    text = open(path, encoding="utf-8").read()
    match = re.match(r"^---\n(.*?)\n---\n?", text, re.S)
    meta = {}
    if match:
        for line in match.group(1).splitlines():
            key, _, value = line.partition(":")
            if key.strip(): meta[key.strip()] = value.strip()
    meta["path"] = path
    return meta, text[match.end():] if match else text

def render(meta, body, fields=FIELDS):
    head = "".join(f"{field}: {meta[field]}\n" for field in fields if meta.get(field))
    return f"---\n{head}---\n{body}"

def record_file_metas(hub_dir):
    records_dir = paths.records_dir(hub_dir)
    if not os.path.isdir(records_dir): return []
    return [parse(os.path.join(records_dir, filename))[0] for filename in sorted(os.listdir(records_dir)) if filename.endswith(".md")]

def record_problem(meta):
    """Why a record file is not read as a record, or None when it is."""
    if ids.kind_of(meta.get("id", "")) != ids.RECORD:
        return f"{os.path.basename(meta['path'])} has no record header with an id: the body replaced the header records.py new wrote; the body belongs below the header, and this record is left out of the index"
    return None

def records(hub_dir):
    record_list = sorted((meta for meta in record_file_metas(hub_dir) if record_problem(meta) is None), key=order_key)
    types = types_of(record_list)
    return [cited_as(record, types) for record in record_list]

def order_key(record):
    """The sort key of a record. records() is the one sort by it; every other
    view of the records keeps the order records() returns them in."""
    return ids.sort_key(record["id"])

def newer(record, than): return order_key(record) > order_key(than)

def ref_order(record_list):
    """A sort key over the text of an id that names a record or one of its parts:
    its record's place in record_list, a record before its parts, and an id whose
    record the list does not hold last, by its text."""
    position = {record["id"]: i for i, record in enumerate(record_list)}
    def key(text):
        record = record_for(record_list, text)
        if record is None: return (1, text)
        return (0, position[record["id"]], ids.read(text, ids.RECORD, ids.REF, ids.CHECK).sub or 0)
    return key

def record_file_problems(hub_dir):
    """Why record files go unread: no header with a record id (the body replaced the
    header `new` wrote), or an id another file also uses. One message per problem."""
    problems, owners = [], []
    for meta in record_file_metas(hub_dir):
        problem = record_problem(meta)
        if problem:
            problems.append(problem); continue
        filename = os.path.basename(meta["path"])
        owner = entry_with_id(owners, meta["id"])
        if owner: owner["files"].append(filename)
        else: owners.append({"id": meta["id"], "files": [filename]})
    problems += [f"{owner['id']} is used by both {' and '.join(owner['files'])}; each record needs its own id" for owner in owners if len(owner["files"]) > 1]
    return problems

def types_of(record_list): return {ids.number(record["id"]): ids.record_type(record["type"]) for record in record_list if ids.record_type(record.get("type")) in TYPES}

def cited_as(record, types):
    typed = {"type": ids.record_type(record["type"])} if record.get("type") else {}
    return {**record, **typed, "file_id": record["id"], "id": ids.canonical(record["id"], types), **{k: ids.rewrite(record[k], types) for k in CITING if record.get(k)}}

def resolver(record_list):
    types = types_of(record_list)
    return lambda text: ids.canonical(text, types)

def record_id(record_list, text, rtype=None):
    parsed = ids.read(text, ids.RECORD, ids.REF)
    rtype = types_of(record_list).get(parsed.n, rtype) if parsed else None
    return ids.render(parsed, rtype) if rtype else ids.normalize(text)

def record_for(record_list, text):
    """The record that text names, itself or through one of its parts, or None."""
    parsed = ids.parse(record_id(record_list, text))
    return entry_with_id(record_list, parsed.record) if parsed and parsed.record else None

def entry_with_id(entries, entry_id):
    return next((entry for entry in entries if ids.same(entry["id"], entry_id)), None)

def find_entry(entries, entry_id):
    entry = entry_with_id(entries, entry_id)
    if not entry: sys.exit(f"{entry_id} not found")
    return entry

def next_id(entries, kind):
    return ids.item(kind, ids.next_number([entry["id"] for entry in entries], kind))

def find(hub_dir, rid):
    record_list = records(hub_dir)
    return find_entry(record_list, record_id(record_list, rid))

def set_fields(record, **fields):
    meta, body = parse(record["path"])
    for key, value in fields.items():
        if value is None: meta.pop(key, None)
        else: meta[key] = value
    open(record["path"], "w", encoding="utf-8").write(render(meta, body))

DESIGN_CHECK, SURVEY = "design check", "survey"
OPEN_ITEMS = {DESIGN_CHECK: "design questions", SURVEY: "survey items"}
BLANK_LINE = r"\n[ \t\r]*\n"
SENTENCE_END = rf"(?:\.\s|\.$|{BLANK_LINE}|\Z)"
IN_PARAGRAPH = r"(?:.|\n(?![ \t\r]*\n))*?"
HEADER_LINES = ((SURVEY, rf"^Surveyed [^:]*:{IN_PARAGRAPH}\bFor:\s*({IN_PARAGRAPH}){SENTENCE_END}"), (DESIGN_CHECK, rf"^Checked [^:]*:\s*({IN_PARAGRAPH}){SENTENCE_END}"))

def check_header(text, name=""):
    named_kind = SURVEY if ids.kind_of(name) == ids.SURVEY else None
    for kind, line in HEADER_LINES:
        if named_kind and kind != named_kind: continue
        match = re.search(line, text, re.M)
        if match: return kind, ids.records_in(match.group(1))
    return named_kind or DESIGN_CHECK, []

def survey_target(text):
    match = re.search(r"^# Survey:\s*(.+)$", text, re.M)
    return match.group(1).strip() if match else "unnamed target"

def check_gloss(hub_dir, check_id, question_number, whole, item):
    path = check_path(hub_dir, check_id)
    if not os.path.exists(path): return None
    if question_number is None: return whole(path)
    found = question_in(path, question_number)
    return item(path, found["text"]) if found else None

def records_cell(check): return ", ".join(check["records"]) or ("paths" if check["kind"] == SURVEY else "")

def question_in(path, question_number):
    return entry_with_id(items_mod().read(path), ids.item(ids.QUESTION, question_number))

def checks(hub_dir):
    checks_dir = paths.checks_dir(hub_dir)
    if not os.path.isdir(checks_dir): return []
    record_list = records(hub_dir)
    canon = resolver(record_list)
    out = []
    for filename in sorted(check_files(checks_dir), key=check_order(record_list)):
        name = ids.check_from_file(filename)
        text = open(os.path.join(checks_dir, filename), encoding="utf-8").read()
        kind, named = check_header(text, name)
        every = items_mod().read(os.path.join(checks_dir, filename))
        n_open = len(items_mod().not_done(every))
        out.append({"name": canon(name), "kind": kind, "records": [canon(ref) for ref in named], "open": n_open, "closed": len(every) - n_open})
    return out


def open_check_items(hub_dir, name): return items_mod().not_done(items_mod().read(check_path(hub_dir, name)))

def open_questions(hub_dir, name):
    questions = open_check_items(hub_dir, name)
    first = items_mod().DESIGN_WEIGHTS[0]
    return questions, [question["id"] for question in questions if question["fields"].get("Weight", "").startswith(first)]

def open_checks(hub_dir, keep=None):
    """(check, open items, settle-first question ids) for each check with open
    items that keep, when given, accepts."""
    for check in checks(hub_dir):
        if check["open"] and (keep is None or keep(check)):
            yield (check, *open_questions(hub_dir, check["name"]))

def settle_refs(check, question_ids): return [ids.in_check(check["name"], question_id) for question_id in question_ids]

def check_files(checks_dir): return [filename for filename in os.listdir(checks_dir) if ids.check_from_file(filename) is not None] if os.path.isdir(checks_dir) else []

def check_order(record_list):
    """A sort key over check file names: the checks of records by ref_order, then
    the surveys in natural order."""
    by_record = ref_order(record_list)
    def key(filename):
        name = ids.check_from_file(filename)
        if ids.kind_of(name) == ids.CHECK: return (0, by_record(name))
        return (1, [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", filename)])
    return key

def check_path(hub_dir, name):
    checks_dir = paths.checks_dir(hub_dir)
    found = next((filename for filename in check_files(checks_dir) if ids.check_from_file(filename) == name or ids.same(ids.check_from_file(filename), name)), None)
    return os.path.join(checks_dir, found or ids.check_file(name))

def slug(text): return re.sub(r"[^a-z0-9]+", "-", text.lower())[:50].strip("-") or "untitled"

GIST_SECTION = {"decision": "Decision", "guidance": "Rule", "brief": "Goal", "design": "Shape", "brainstorm": "Leaning"}
TYPE_ORDER = ("guidance", "design", "pieces", "plan", "brief", "decision", "brainstorm")

def first_sentences(para, at_least=40):
    """Sentences from the start until at least `at_least` characters. Periods
    inside code spans and in e.g., i.e., etc., and vs. do not end a sentence."""
    spans = []
    def hide(match):
        spans.append(match.group(0)); return f"\x00{len(spans) - 1}\x00"
    sentence_text = re.sub(r"`[^`]*`", hide, para)
    sentence_text = re.sub(r"\b(e\.g|i\.e|etc|vs|cf)\.", lambda match: match.group(0).replace(".", "\x01"), sentence_text)
    parts = re.split(r"(?<=[.!?])\s+", sentence_text)
    out = ""
    for part in parts:
        out = (out + " " + part).strip()
        if len(out) >= at_least: break
    out = out.replace("\x01", ".")
    return re.sub(r"\x00(\d+)\x00", lambda match: spans[int(match.group(1))], out)

def gist(record, limit=220):
    """The record's first sentences of substance: the start of its Decision,
    Goal, Shape, or Leaning section, else of its body; the first item of a
    list; when that ends in a colon, the first item of the list it
    introduces. Tables, headings, and code blocks are skipped."""
    _, body = parse(record["path"])
    body = re.sub(r"^# .*\n", "", body.lstrip("\n"), count=1)
    sec = GIST_SECTION.get(record.get("type", ""))
    text = (body_section(body, sec) if sec else "") or re.sub(r"^## .*$", "", body, flags=re.M)
    text = re.sub(r"```.*?```", "", text, flags=re.S)
    blocks = []
    for block in re.split(r"\n\s*\n", text):
        lines = [line for line in block.strip().splitlines() if line.strip() and not line.lstrip().startswith(("|", "#"))]
        if not lines: continue
        if LIST_RE.match(lines[0]):
            item = [LIST_RE.sub("", lines[0])]
            for line in lines[1:]:
                if LIST_RE.match(line): break
                item.append(line.strip())
            blocks.append(" ".join(item))
        else:
            blocks.append(" ".join(line.strip() for line in lines))
        if len(blocks) == 2: break
    if not blocks: return ""
    para = re.sub(r"\s+", " ", blocks[0]).strip()
    para = para if para.endswith(":") else first_sentences(para)
    if para.endswith(":") and len(blocks) > 1:
        para += " " + first_sentences(re.sub(r"\s+", " ", blocks[1]).strip())
    if len(para) > limit: para = para[:limit].rsplit(" ", 1)[0].rstrip(",;:") + " …"
    return para

def type_rank(record): return TYPE_ORDER.index(record["type"]) if record.get("type") in TYPE_ORDER else len(TYPE_ORDER)

def ordered(record_list):
    """By type, each type in the order record_list holds, as records() gives it."""
    return sorted(record_list, key=type_rank)

def overview_state(hub_dir):
    """(through id or None, basis in the file or None, current basis, ids added since)."""
    record_list = records(hub_dir)
    basis = basis_of(record_list)
    path = paths.overview(hub_dir)
    if not os.path.exists(path): return None, None, basis, [record["id"] for record in record_list]
    head = open(path, encoding="utf-8").read(600)
    match = re.search(rf"through ({ids.pattern(ids.RECORD)}|{NO_RECORDS}) \(basis ([0-9a-f]+)\)", head)
    if not match: return None, None, basis, [record["id"] for record in record_list]
    through = match.group(1)
    by_order = ref_order(record_list)
    added = [record["id"] for record in record_list if through == NO_RECORDS or by_order(record["id"]) > by_order(through)]
    return resolver(record_list)(through), match.group(2), basis, added

def basis_of(record_list):
    import hashlib
    key = "|".join(f"{record['file_id']}:{record.get('status', '')}:{record.get('area', '')}:{record.get('title', '')}" for record in record_list)
    return hashlib.sha1(key.encode()).hexdigest()[:10]

def overview_line(hub_dir):
    through, old, basis, added = overview_state(hub_dir)
    if through is None:
        missing = not os.path.exists(paths.overview(hub_dir))
        return ("No overview yet" if missing else "The overview has no stamp") + "; say \"refresh the overview\"."
    if old == basis: return f"Overview: [overview.md](overview.md), current (through {through})."
    since = f"; {', '.join(added)} came after" if added else "; statuses or areas changed since"
    return f"Overview: [overview.md](overview.md), stale (through {through}{since}); say \"refresh the overview\"."

GENERATED = "Generated by records.py from the feature's records after every change; never edit it, since edits are lost. A change of substance is a new record."
PAST = ("superseded", "discarded")
FENCE_RE = re.compile(r"^\s*(```|~~~)")

def by_area(record_list):
    areas = list(dict.fromkeys(record["area"] for record in record_list if record.get("area")))
    wide = [record for record in record_list if not record.get("area")]
    return ([("Feature-wide", wide)] if wide else []) + [(area, [record for record in record_list if record.get("area") == area]) for area in areas]

def demoted(text, levels=2):
    out, fenced = [], False
    for line in text.splitlines():
        if FENCE_RE.match(line): fenced = not fenced
        elif not fenced: line = re.sub(r"^#{1,6}(?=[ \t]|$)", lambda match: "#" * min(6, len(match.group(0)) + levels), line)
        out.append(line)
    return "\n".join(out)

def fate(record):
    if record.get("superseded_by"): return f"superseded by {record['superseded_by']}"
    if record.get("status") == "discarded" and record.get("note"): return f"discarded: {record['note']}"
    return record.get("status", "")

def concatenate(hub_dir, worktree):
    if not started(hub_dir): return
    out_path = paths.feature_md(hub_dir)
    here = os.path.dirname(out_path)
    record_list = records(hub_dir)
    groups = [(area, ordered(grp)) for area, grp in by_area([record for record in record_list if record.get("status") not in PAST])]
    current = [record for _, grp in groups for record in grp]
    past = [record for record in record_list if record.get("status") in PAST]
    rows = [f"# Feature: {feature_name(hub_dir)}", "", GENERATED, "", "## Summary", "", feature_summary(hub_dir) or "None yet.", "", "## Contents", ""]
    if len(record_list) >= 5: rows += [overview_line(hub_dir), ""]
    rows += [f"- {record['id']}: {record.get('title', '')}" for record in current] or ["No active records." if record_list else "None yet."]
    rows.append("")
    parked = backlog_mod().feature_ideas(worktree)
    if parked:
        rows += ["## Ideas", "", f"Parked, {len(parked)}, in the backlog; `backlog.py list <worktree> --parked --full` shows them with why and when.", ""]
        rows += [f"- **{item['qualified']}**{' (' + item['area'] + ')' if item.get('area') else ''}: {item.get('title', '')}" for item in parked] + [""]
    check_list = checks(hub_dir)
    if check_list:
        rows += ["## Checks", "", "| Check | Records | Open | Closed |", "| --- | --- | --- | --- |"]
        rows += [f"| [{check['name']}]({os.path.relpath(check_path(hub_dir, check['name']), here)}) | {records_cell(check)} | {check['open']} | {check['closed']} |" for check in check_list] + [""]
    for area, grp in groups:
        rows += [f"## {area}", ""]
        for record in grp: rows += [demoted(parse(record["path"])[1].strip()), ""]
    if past:
        rows += ["## Superseded and discarded", ""]
        rows += [f"- {record['id']}: [{record.get('title', '')}]({os.path.relpath(record['path'], here)}), {fate(record)}" for record in past] + [""]
    write_atomic(out_path, "\n".join(rows).rstrip("\n") + "\n")

def rules(hub_dir, area=None):
    """Active guidance as (record, rule) pairs, feature-wide first, filtered
    to an area plus the feature-wide ones when one is given."""
    record_list = [record for record in records(hub_dir) if record.get("type") == "guidance" and record.get("status") == "active"]
    if area is not None: record_list = [record for record in record_list if not record.get("area") or record.get("area") == area]
    return [(record, gist(record, limit=400)) for record in sorted(record_list, key=lambda record: record.get("area", ""))]

def labeled(label, text):
    """A bold label and its text: inline for one paragraph, below it for lists
    or several paragraphs."""
    if not text: return []
    if "\n\n" in text or re.match(r"^\s*(?:[-*+]|\d+\.)\s", text): return [f"**{label}:**", "", text, ""]
    return [f"**{label}:** " + re.sub(r"\s*\n\s*", " ", text), ""]

def rule_lines(heading, body, rule):
    return [f"### {heading}", "", body_section(body, "Rule") or rule, ""] + labeled("Why", body_section(body, "Why")) + labeled("Applies to", body_section(body, "Applies to"))


def branch_notes(worktree):
    path = paths.notes(worktree)
    if not os.path.exists(path): return None, []
    sections = dict(headings(open(path, encoding="utf-8").read(), "##"))
    return sections.get("Purpose", ""), headings(sections.get("Guidance", ""), "###")

BRANCH_NAME_RE = re.compile(r"\b(?:feat|fix|chore|refactor|docs|test|hotfix|release)/[\w.-]+")

def code_named(text):
    for tok in re.findall(r"`([^`]+)`", text):
        if re.search(r"[/.(_]|[a-z][A-Z]", tok): return tok
    match = BRANCH_NAME_RE.search(text)
    return match.group(0) if match else None

def lint(label, text):
    tok = code_named(text)
    if not tok: return []
    start = re.sub(r"\s+", " ", text).strip()
    start = start if len(start) <= 60 else start[:60].rsplit(" ", 1)[0] + "..."
    return [f'warning: {label}: "{start}" names {tok}; guidance is for principles, consider a decision, requirement, or Purpose']

def noise(context):
    if not context or not os.path.exists(context): return ""
    return body_section(open(context, encoding="utf-8").read(), "Known noise")

REVIEW_SKILL = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "skills", "review")
TRACKING = os.path.join(REVIEW_SKILL, "tracking.md")
ROUTING = os.path.join(REVIEW_SKILL, "routing.md")

class PlainName(NamedTuple):
    phrase: str
    description: str

def read_plain_names(path):
    if not path or not os.path.exists(path): return {}
    rows = table_rows(section(open(path, encoding="utf-8").read(), "Plain names"))
    return {row["Lens"].strip("`"): PlainName(row.get("Say it as", ""), row.get("Described as", "")) for row in rows if row.get("Lens")}

def phrase_of(names, lens):
    return names[lens].phrase if lens in names else lens.replace("-", " ")

def phrases(names, lenses):
    return ", ".join(phrase_of(names, lens) for lens in lenses)

def joined(words):
    return " and ".join(words) if len(words) < 3 else ", ".join(words[:-1]) + ", and " + words[-1]

def branch_scope_rule():
    return body_section(open(TRACKING, encoding="utf-8").read(), "Branch scope")

def guidance(worktree, area=None, context=None):
    purpose, branch_rules = branch_notes(worktree)
    out = ["# Guidance", "", "These are the user's standing rules for this worktree, narrowest scope first: the branch, then the feature. A rule that cannot hold is raised, not silently broken.", "",
           "## Branch scope", "", branch_scope_rule(), "", "### Purpose", "", purpose or ("No branch notes in this worktree." if purpose is None else "The branch notes have no Purpose."), "",
           "## Branch guidance", ""]
    warnings = []
    for rule, body in branch_rules:
        out += [f"### {rule}", "", body, ""]
        warnings += lint("branch", rule)
    if not branch_rules: out += ["None.", ""]
    hub_dir = hub(worktree)
    if started(hub_dir):
        out += ["## Feature guidance", ""]
        feature_rules = rules(hub_dir, area)
        for record, rule in feature_rules:
            _, body = parse(record["path"])
            out += rule_lines(f"{record['id']}. {record.get('title', '')}" + (f" ({record['area']})" if record.get("area") else ""), body, rule)
            warnings += lint(record["id"], body_section(body, "Rule") or rule)
        if not feature_rules: out += ["None.", ""]
    known = noise(context)
    if known: out += ["## Repository noise", "", "Patterns that look wrong but are intentional in this repository; do not report them.", "", known, ""]
    return "\n".join(out).rstrip("\n") + "\n", warnings

def numbered(body):
    return {int(re.match(r"\d+", text).group(0)): text.strip() for text in re.split(r"^(?=\d+\.\s)", body, flags=re.M)[1:]}

def plan_steps(record):
    return numbered(parse(record["path"])[1].split("\n## ", 1)[0])

def misplaced_steps(record):
    """Why a plan with no readable steps has none: its numbered steps sit under a
    `## ` heading, which plan_steps does not read. None when the plan has steps or none at all."""
    if plan_steps(record): return None
    under_heading = parse(record["path"])[1].partition("\n## ")[2]
    if not numbered(under_heading): return None
    return f"plan {record['id']} has numbered steps under a '## ' heading; steps are read only directly under the title, before the first '## ' heading"

def plan_step(hub_dir, ref):
    parsed = ids.read(ref, ids.REF)
    record = record_for(records(hub_dir), ref) if parsed else None
    plan = record if record and record.get("type") == "plan" else None
    return plan, plan_steps(plan).get(parsed.sub) if plan else None

def plan_pieces(hub_dir):
    """{code: name} of the plan's pieces, from the overview's Plan table, whose
    first column starts with the piece's code ("C core harness")."""
    path = paths.overview(hub_dir)
    if not os.path.exists(path): return {}
    out = {}
    for line in section(open(path, encoding="utf-8").read(), "Plan").splitlines():
        cells = table_cells(line) if line.strip().startswith("|") else []
        match = re.match(r"^([A-Z][A-Z0-9]{0,3})\s+(.+)$", cells[0]) if cells else None
        if match and match.group(1) != "Piece": out[match.group(1)] = re.sub(r"`", "", match.group(2)).strip()
    return out

def load_script(name):
    spec = importlib.util.spec_from_file_location(name.replace(".py", ""), os.path.join(os.path.dirname(os.path.abspath(__file__)), name))
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module

class Lookup(NamedTuple):
    hub_dir: str
    here: str
    record_list: list

    def record(self, parsed): return record_for(self.record_list, parsed.record)

    def record_id(self, parsed):
        record = self.record(parsed)
        return record["id"] if record else parsed.record

def gloss_record(lookup, parsed, normalized):
    record = lookup.record(parsed)
    if not record: return None
    return f"{record.get('type')}: {record.get('title')}" + ("" if record.get("status") in ("active", "") else f" ({record.get('status')})")

def gloss_ref(lookup, parsed, normalized):
    build_script = load_script("build.py")
    rid = lookup.record_id(parsed)
    _, items = build_script.spec_requirements(lookup.hub_dir, rid)
    _, step = plan_step(lookup.hub_dir, normalized)
    if items and parsed.sub in items: return f"requirement of {rid}: {build_script.label(items[parsed.sub])}"
    if step is not None: return f"step {parsed.sub} of plan {rid}: {build_script.step_piece(step)}"

def gloss_check(lookup, parsed, normalized):
    return check_gloss(lookup.hub_dir, ids.check(parsed.record, parsed.sub), parsed.q, lambda _: f"design check of {lookup.record_id(parsed)}", lambda _, text: f"design question: {text}")

def gloss_survey(lookup, parsed, normalized):
    survey_of = lambda file_path: f"survey of {survey_target(open(file_path, encoding='utf-8').read())}"
    return check_gloss(lookup.hub_dir, ids.survey(parsed.n), parsed.q, survey_of, lambda file_path, text: f"item {parsed.q} of {survey_of(file_path)}: {text}")

def gloss_backlog(lookup, parsed, normalized):
    backlog_script = backlog_mod(); item = backlog_script.lookup(lookup.here, normalized)
    if item: return f"{backlog_script.kind_name(item)} ({item.get('status')})" + (f": {item['title']}" if item.get("title") else "")

def gloss_build(lookup, parsed, normalized):
    entry = entry_with_id(load_script("build.py").log_entries(lookup.here), normalized)
    if not entry: return None
    if parsed.kind == ids.MILESTONE: prefix = "milestone: "
    elif entry["f"].get("Record"): prefix = f"handoff for {entry['f']['Record']}: "
    else: prefix = "handoff: "
    return prefix + entry["title"]

def gloss_pass(lookup, parsed, normalized):
    entry = entry_with_id(load_script("passes.py").read(paths.passes(lookup.here)), normalized)
    if entry: return f"pass: {entry['title']}"

def gloss_deferred(lookup, parsed, normalized):
    entry = entry_with_id(load_script("deferred.py").read(paths.deferred(lookup.here)), normalized)
    if entry: return f"deferred item: {entry['text']}"

GLOSS_BY_KIND = {ids.RECORD: gloss_record, ids.REF: gloss_ref, ids.CHECK: gloss_check, ids.SURVEY: gloss_survey, ids.BACKLOG: gloss_backlog,
                 ids.BUILD: gloss_build, ids.MILESTONE: gloss_build, ids.PASS: gloss_pass, ids.DEFERRED: gloss_deferred}

def name_of(lookup, pieces, raw):
    token = raw.strip().rstrip(",.;:")
    normalized = ids.normalize(token)
    parsed = ids.parse(normalized)
    gloss_kind = GLOSS_BY_KIND.get(parsed.kind) if parsed else None
    name = None
    try:
        if gloss_kind: name = gloss_kind(lookup, parsed, normalized)
    except SystemExit:
        pass
    if name is None and token in pieces: name = f"plan piece: {pieces[token]}"
    return f"{token}: {name or 'unknown'}"

def names(worktree, wanted):
    hub_dir = hub(worktree)
    lookup = Lookup(hub_dir, os.path.abspath(worktree), records(hub_dir))
    pieces = plan_pieces(hub_dir)
    return [name_of(lookup, pieces, raw) for raw in wanted]

ID_RE = re.compile(rf"(?<!\w)({ids.pattern(ids.CHECK, ids.SURVEY, ids.REF, ids.RECORD, ids.BUILD, ids.MILESTONE, ids.PASS, ids.BACKLOG, ids.DEFERRED)})(?![\w.]?\d)('s)?")

def gloss(worktree, text, limit=50):
    """The text with each id's first plain mention followed by its short name,
    so text shown to the user never leaves an id bare. An id already glossed
    ("R31 (the chunk plan)", "the chunk plan (R31)") stays as it is, and so do
    its later mentions and ids inside quotes, which are things to type."""
    found = list(ID_RE.finditer(text))
    mentioned = list(dict.fromkeys(match.group(1) for match in found))
    known, titles = {}, {}
    for line in names(worktree, mentioned) if mentioned else []:
        cited, _, name = line.partition(": ")
        if name == "unknown": continue
        known[cited] = name if len(name) <= limit else name[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"
        titles[cited] = name.partition(": ")[2][:20]
    def glossed(match):
        before, after = text[:match.start()], text[match.end():]
        named = titles.get(match.group(1)) and after.lstrip(":").startswith(" " + titles[match.group(1)])
        return named or (after.startswith(" (") and not after.startswith(" (new)")) or (before.endswith("(") and after.startswith(")"))
    def quoted(match):
        line = text[:match.start()].rsplit("\n", 1)[-1]
        return line.count('"') % 2 == 1 or line.count("`") % 2 == 1
    done = {match.group(1) for match in found if glossed(match)}
    def sub(match):
        cited = match.group(1)
        if cited in done or cited not in known or quoted(match): return match.group(0)
        done.add(cited); return f"{match.group(0)} ({known[cited]})"
    return ID_RE.sub(sub, text)

def area_designs(record_list):
    """(area, active decisions, newest active design or None, the decisions newer
    than it) for each area of the active records, feature-wide first. record_list
    is in the order records() gives."""
    live = [record for record in record_list if record.get("status") == "active"]
    for area in sorted({record.get("area", "") for record in live}):
        decs = [record for record in live if record.get("area", "") == area and record.get("type") == "decision"]
        designs = [record for record in live if record.get("area", "") == area and record.get("type") == "design"]
        newest = designs[-1] if designs else None
        yield area, decs, newest, [record for record in decs if newest and newer(record, newest)]

def suggestions(hub_dir):
    """Records worth writing: roll-up designs, plans, and a stale overview."""
    record_list = records(hub_dir); live = [record for record in record_list if record.get("status") == "active"]
    out = []
    for area, decs, newest, later in area_designs(record_list):
        name = area or "the feature-wide records"
        if len(decs) >= 3 and not newest:
            out.append(f"{name}: {len(decs)} active decisions and no design; roll them up into a design that cites them.")
        elif newest:
            cited = {match.group(1) for match in ID_RE.finditer(parse(newest["path"])[1])}
            uncited = [record["id"] for record in later if record["id"] not in cited]
            if len(uncited) >= 3: out.append(f"{name}: design {newest['id']} predates {len(uncited)} active decisions ({', '.join(uncited)}); supersede it with one that includes them.")
    plans = [record for record in live if record.get("type") in ("plan", "pieces")]
    planlike = [record for record in live if record.get("type") == "decision" and re.search(r"\b(chunks|ordering|order of|sequenc\w*|dependencies|phases|milestones|pieces|plan|roadmap|breakdown)\b", record.get("title", ""), re.I)]
    if not plans:
        if planlike:
            cited = ", ".join(record["id"] for record in planlike)
            out.append(f"No plan yet, but {cited} set pieces or their order; file a plan (or pieces) record from {'them' if len(planlike) > 1 else 'it'}, so the order of work has one home.")
        if not planlike and (len({record.get('area', '') for record in live}) > 2 or len(live) >= 10):
            out.append("No plan or pieces record yet; write one for the order of work.")
    if len(record_list) >= 5:
        through, old, basis, added = overview_state(hub_dir)
        if through is None or old != basis: out.append("The overview is missing or stale; refresh it.")
    return out

def built_specs(rows):
    return {row.spec for row in rows if (row.items or row.dropped) and row.done >= set(row.items)}

class Built(NamedTuple):
    specs: set
    records: dict
    unread: list

def commits_by_record(build_script, entries, record_list):
    found = build_script.built_records(entries, resolver(record_list))
    return {ref: [build_script.commit_of(entry) for entry in found[ref]] for ref in sorted(found, key=ref_order(record_list))}

def cited(refs):
    return ", ".join(f"{ref} ({', '.join(commits)})" for ref, commits in refs.items())

def build_log(hub_dir):
    build_script = load_script("build.py")
    repos = workspace_rows(hub_dir)
    lines, direct, built = [], [], Built(set(), {}, [])
    record_list = records(hub_dir)
    hub_repo = row_named(repos, hub_dir) or config.repo_of(hub_dir).name
    repo_at = {}
    for repo, worktree in [(hub_repo, hub_dir), *repos.items()]: repo_at.setdefault(worktree, repo)
    for worktree, repo in repo_at.items():
        if not os.path.isdir(worktree) or not os.access(worktree, os.R_OK | os.X_OK):
            built.unread.append(repo); lines.append(f"{repo}: (worktree {worktree} {'cannot be read' if os.path.isdir(worktree) else 'does not exist'}; its build log is not counted)"); continue
        if not os.path.exists(paths.build_log(worktree)): continue
        try:
            entries = build_script.log_entries(worktree)
            rows = build_script.progress(worktree, entries)
        except (SystemExit, OSError) as e:
            built.unread.append(repo); lines.append(f"{repo}: (build log unreadable: {e})"); continue
        lines += [f"{repo}: {line}" for line in build_script.progress_lines(rows)]
        built.specs.update(built_specs(rows))
        mine = commits_by_record(build_script, entries, record_list)
        if mine: direct.append(f"{repo}: records built directly: {cited(mine)}")
        for ref, commits in mine.items(): built.records.setdefault(ref, []).extend(commits)
    lines += direct + plan_lines(hub_dir, built, hub_repo)
    return lines or ["nothing built yet"], built

def successor(recs, rid):
    seen = set()
    while rid not in seen and recs.get(rid, {}).get("status") == "superseded" and recs[rid].get("superseded_by"):
        seen.add(rid); rid = recs[rid]["superseded_by"]
    return rid

def step_built(build_script, ref, text, built, recs):
    canon = resolver(recs.values())
    named = [successor(recs, canon(mention)) for mention in ids.records_in(build_script.step_piece(text), refs=False)]
    return ref in built.records or (bool(named) and all(named_ref in built.specs or named_ref in built.records for named_ref in named))

def steps_built(hub_dir, record, built):
    build_script = load_script("build.py")
    recs = {record["id"]: record for record in records(hub_dir)}
    steps = plan_steps(record)
    return [number for number, text in steps.items() if step_built(build_script, ids.ref(record["id"], number), text, built, recs)], len(steps)

def plan_lines(hub_dir, built, repo):
    out = []
    for record in records(hub_dir):
        if record.get("type") != "plan" or record.get("status") != "active": continue
        done, _ = steps_built(hub_dir, record, built)
        if done: out.append(f"{record.get('repo') or repo}: {record['id']} steps built: {', '.join(map(str, done))}")
    return out

def built_mark(hub_dir, record, built):
    if record["type"] not in load_script("build.py").BUILDABLE: return ""
    unproven = "unknown" if built.unread else "no"
    if record["type"] == "brief": return f"; built: {'yes' if record['id'] in built.specs else unproven}"
    if record["type"] == "decision":
        commits = built.records.get(record["id"])
        return f"; built: yes ({', '.join(commits)})" if commits else f"; built: {unproven}"
    done, total = steps_built(hub_dir, record, built)
    count, which = f"{len(done)} of {total} steps", ", ".join(map(str, done))
    if built.unread and len(done) < total: return f"; built: unknown (at least {count}" + (f": {which})" if done else ")")
    return f"; built: {count}" + (f" ({which})" if done else "")

def idea_line(item):
    backlog_script = backlog_mod()
    state = item.get("outcome") or f"parked. Why: {backlog_script.prose(item, 'why') or '-'}. When: {backlog_script.prose(item, 'when') or '-'}"
    return f"- {item['qualified']} ({item.get('area') or 'feature-wide'}): {item.get('title', '')}. Status: {state}."

def open_item_lines(hub_dir, check):
    return [f"- {ids.in_check(check['name'], item['id'])} ({(item['fields'].get('Weight') or '?').split()[0]}): {item['text']}"
            for item in open_check_items(hub_dir, check["name"])]

def brief_open_items(body):
    return re.findall(r"^\s*[-*] \[ \] (.*)$", section(body, "Open items"), re.M)

def digest(hub_dir, worktree):
    record_list = records(hub_dir)
    out = []
    out += ["# Summary", "", feature_summary(hub_dir) or "(none)", ""]
    live = [record for record in record_list if record.get("status") == "active" and record.get("type") != "brainstorm"]
    lines, built = build_log(hub_dir)
    for record in sorted(live, key=lambda record: (record.get("area", ""), type_rank(record))):
        _, body = parse(record["path"])
        out += [f"===== {record['id']} {record['type']} (area: {record.get('area') or 'feature-wide'}; from: {record.get('from') or '-'}; supersedes: {record.get('supersedes') or '-'}{built_mark(hub_dir, record, built)})", body.strip(), ""]
    out += ["# Brainstorms (history; one line each)", ""]
    out += [f"- {record['id']} ({record.get('area') or 'feature-wide'}): {record.get('title', '')}. {gist(record)}" for record in record_list if record.get("type") == "brainstorm"] + [""]
    out += ["# Superseded or discarded (ids only)", "", ", ".join(f"{record['id']} {record.get('status')}" for record in record_list if record.get("status") in ("superseded", "discarded")) or "none", ""]
    check_list = checks(hub_dir)
    for kind, words in OPEN_ITEMS.items():
        out += [f"# Open {words}", ""] + [line for check in check_list if check["kind"] == kind for line in open_item_lines(hub_dir, check)] + [""]
    out += ["# Build progress", ""] + lines
    out += ["", "# Ideas", ""]
    out += [idea_line(idea) for idea in backlog_mod().feature_ideas(worktree, include_closed=True)] or ["none"]
    out += ["", "# Open items in active briefs", ""]
    for record in live:
        if record["type"] != "brief": continue
        _, body = parse(record["path"])
        out += [f"- {record['id']}: {item}" for item in brief_open_items(body)]
    return "\n".join(out) + "\n"

def stamp_overview(hub_dir, worktree):
    path = paths.overview(hub_dir)
    if not os.path.exists(path): sys.exit(f"{path} does not exist; write it first")
    record_list = records(hub_dir)
    last = record_list[-1]["id"] if record_list else NO_RECORDS
    text = open(path, encoding="utf-8").read()
    text = re.sub(r"^Generated .* \(basis [0-9a-f]+\)\..*\n+", "", text, flags=re.M)
    lines = text.split("\n", 1)
    stamp = (f"Generated {datetime.date.today().isoformat()} through {last} (basis {basis_of(record_list)}). Do not edit:"
             " regenerate it by saying \"refresh the overview\"; a change of substance is a new record.\n\n")
    text = lines[0] + "\n\n" + stamp + (lines[1].lstrip("\n") if len(lines) > 1 else "")
    open(path, "w", encoding="utf-8").write(text)
    concatenate(hub_dir, worktree)
    return last

def items_mod(): return load_script("items.py")

def backlog_mod(): return load_script("backlog.py")

def area_for(worktree, ref):
    normalized = ids.normalize(ref)
    parsed = ids.parse(normalized)
    if not parsed or parsed.kind not in ids.RECORD_KINDS or names(worktree, [normalized])[0].endswith(": unknown"): sys.exit(f"{ref} is not a record, requirement, or design question in this feature")
    return find(hub(worktree), parsed.record).get("area", "")

def stored_sources(text, record_list):
    """(the parts of --from text as stored, the records they cite): one part per
    comma, an id in its canonical form and any other text as typed."""
    canon = resolver(record_list)
    parts = [part.strip() for part in text.split(",") if part.strip()] if text else []
    parts = [canon(ids.normalize(part)) if ids.parse(ids.normalize(part)) else part for part in parts]
    cited = [entry_with_id(record_list, part) for part in parts if ids.kind_of(part) == ids.RECORD]
    return parts, [record for record in cited if record]

def inherited_area(old, cited):
    """The area of a new record given none: the area of the record it supersedes,
    else the one area its cited records share, else feature-wide."""
    if old: return old.get("area", "")
    areas = {record.get("area", "") for record in cited}
    return areas.pop() if len(areas) == 1 else ""

def start_feature(worktree, name, summary=""):
    hub_dir = hub(worktree)
    repo_name = config.repo_of(hub_dir).name
    paths.ensure(hub_dir); os.makedirs(paths.records_dir(hub_dir), exist_ok=True)
    path = paths.feature_meta(hub_dir)
    if os.path.exists(path): sys.exit(f"{path} already exists")
    open(path, "w", encoding="utf-8").write(
        f"# Feature: {name}\n\nStarted {datetime.date.today().isoformat()} in {repo_name} ({hub_dir}). Edit freely.\n\n"
        f"## Summary\n\n{summary or 'One paragraph: what the feature is for and who it serves.'}\n")
    concatenate(hub_dir, worktree)
    return path

def new_record(worktree, rtype, title, src="", area=None, repo=None, supersedes=None):
    hub_dir = hub(worktree)
    record_list = records(hub_dir); num = ids.next_number([record["id"] for record in record_list], ids.RECORD)
    old = find(hub_dir, supersedes) if supersedes else None
    parts, cited = stored_sources(src, record_list)
    area = area if area is not None else inherited_area(old, cited)
    meta = {"id": ids.record(num, rtype), "type": rtype, "title": title.rstrip("."), "date": datetime.date.today().isoformat(),
            "repo": repo or config.repo_of(worktree).name, "area": slug(area) if area else "",
            "status": "" if rtype == "brainstorm" else "active",
            "from": ", ".join(parts),
            "supersedes": old["id"] if old else ""}
    path = os.path.join(paths.records_dir(hub_dir), ids.record_file(num, rtype, slug(title)))
    open(path, "w", encoding="utf-8").write(render(meta, f"\n# {meta['id']}. {meta['title']}\n\n"))
    if old: set_fields(old, status="superseded", superseded_by=meta["id"])
    concatenate(hub_dir, worktree)
    return meta, path

def main():
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="cmd", required=True)
    subparsers.add_parser("hub").add_argument("wt")
    start_parser = subparsers.add_parser("start"); start_parser.add_argument("wt"); start_parser.add_argument("name"); start_parser.add_argument("--summary", default="")
    new_parser = subparsers.add_parser("new"); new_parser.add_argument("wt"); new_parser.add_argument("type", type=ids.record_type, choices=TYPES); new_parser.add_argument("title")
    new_parser.add_argument("--repo"); new_parser.add_argument("--from", dest="src"); new_parser.add_argument("--supersedes"); new_parser.add_argument("--area")
    list_parser = subparsers.add_parser("list"); list_parser.add_argument("wt"); list_parser.add_argument("--type", type=ids.record_type, choices=TYPES); list_parser.add_argument("--active", action="store_true"); list_parser.add_argument("--repo"); list_parser.add_argument("--area")
    subparsers.add_parser("areas").add_argument("wt")
    tag_parser = subparsers.add_parser("tag"); tag_parser.add_argument("wt"); tag_parser.add_argument("rid"); tag_parser.add_argument("--area")
    rename_area_parser = subparsers.add_parser("rename-area"); rename_area_parser.add_argument("wt"); rename_area_parser.add_argument("old"); rename_area_parser.add_argument("new")
    path_parser = subparsers.add_parser("path"); path_parser.add_argument("wt"); path_parser.add_argument("rid")
    discard_parser = subparsers.add_parser("discard"); discard_parser.add_argument("wt"); discard_parser.add_argument("rid"); discard_parser.add_argument("--note")
    reactivate_parser = subparsers.add_parser("reactivate"); reactivate_parser.add_argument("wt"); reactivate_parser.add_argument("rid")
    subparsers.add_parser("index").add_argument("wt")
    for command in ("digest", "stamp-overview", "overview-status", "suggest"): subparsers.add_parser(command).add_argument("wt")
    names_parser = subparsers.add_parser("names"); names_parser.add_argument("wt"); names_parser.add_argument("ids", nargs="+")
    guidance_parser = subparsers.add_parser("guidance"); guidance_parser.add_argument("wt"); guidance_parser.add_argument("--area"); guidance_parser.add_argument("--for", dest="ref"); guidance_parser.add_argument("--context"); guidance_parser.add_argument("--out")
    args = parser.parse_args()

    if args.cmd == "hub":
        print(hub(args.wt)); return
    if args.cmd == "guidance":
        if args.ref and args.area is not None: sys.exit("--for and --area both choose the area; give one")
        text, warnings = guidance(args.wt, area_for(args.wt, args.ref) if args.ref else args.area, args.context)
        for warning in warnings: print(warning, file=sys.stderr)
        if args.out:
            os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
            open(args.out, "w", encoding="utf-8").write(text); print(args.out)
        else: sys.stdout.write(text)
        return
    hub_dir = hub(args.wt)
    if args.cmd == "start":
        print(start_feature(args.wt, args.name, args.summary)); return
    if not started(hub_dir):
        sys.exit(f"no feature in {paths.feature_dir(hub_dir)}; start one with: records.py start {args.wt} \"name\"")

    if args.cmd == "new":
        meta, path = new_record(args.wt, args.type, args.title, args.src, args.area, args.repo, args.supersedes)
        print(f"{meta['id']} {path}" + (f" (area {meta['area']})" if meta["area"] else "") + (f" (supersedes {meta['supersedes']})" if meta["supersedes"] else ""))
    elif args.cmd == "list":
        for record in records(hub_dir):
            if args.type and record.get("type") != args.type: continue
            if args.repo and record.get("repo") != args.repo: continue
            if args.area is not None and record.get("area", "") != ("" if args.area == "-" else args.area): continue
            if args.active and (record.get("type") == "brainstorm" or record.get("status") != "active"): continue
            extra = "; ".join(f"{field}: {record[field]}" for field in ("from", "supersedes", "superseded_by", "note") if record.get(field))
            print(f"{record['id']} {record.get('type','')}: {record.get('title','')}  [{record.get('repo','')}{' ' + record['area'] if record.get('area') else ''} {record.get('date','')} {record.get('status','') or 'record'}{'; ' + extra if extra else ''}]  {os.path.relpath(record['path'], hub_dir)}")
    elif args.cmd == "path":
        print(find(hub_dir, args.rid)["path"])
    elif args.cmd == "discard":
        record = find(hub_dir, args.rid)
        if record.get("type") == "brainstorm": sys.exit("brainstorms have no status; they stay as history")
        set_fields(record, status="discarded", note=args.note); concatenate(hub_dir, args.wt); print(f"{record['id']} discarded")
    elif args.cmd == "reactivate":
        record = find(hub_dir, args.rid); set_fields(record, status="active", superseded_by=None, note=None); concatenate(hub_dir, args.wt); print(f"{record['id']} active")
    elif args.cmd == "areas":
        area_stats = {}
        for record in records(hub_dir):
            area = record.get("area") or "(feature-wide)"
            stats = area_stats.setdefault(area, {"n": 0, "active": 0, "last": ""})
            stats["n"] += 1; stats["active"] += record.get("status") == "active"; stats["last"] = max(stats["last"], record.get("date", ""))
        for area, stats in area_stats.items(): print(f"{area}\t{plural(stats['n'], 'record')}, {stats['active']} active, last {stats['last']}")
    elif args.cmd == "tag":
        record = find(hub_dir, args.rid); set_fields(record, area=slug(args.area) if args.area else None); concatenate(hub_dir, args.wt)
        print(f"{record['id']} " + (f"area {slug(args.area)}" if args.area else "feature-wide"))
    elif args.cmd == "rename-area":
        hit = [record for record in records(hub_dir) if record.get("area") == args.old]
        if not hit: sys.exit(f"no record has area {args.old}")
        for record in hit: set_fields(record, area=slug(args.new))
        concatenate(hub_dir, args.wt); print(f"{len(hit)} records moved from {args.old} to {slug(args.new)}")
    elif args.cmd == "index":
        for problem in record_file_problems(hub_dir): print(f"warning: {problem}", file=sys.stderr)
        for record in records(hub_dir):
            problem = record.get("type") == "plan" and misplaced_steps(record)
            if problem: print(f"warning: {problem}", file=sys.stderr)
        concatenate(hub_dir, args.wt); print(paths.feature_md(hub_dir))
    elif args.cmd == "digest":
        sys.stdout.write(digest(hub_dir, args.wt))
    elif args.cmd == "stamp-overview":
        print(f"overview stamped through {stamp_overview(hub_dir, args.wt)}")
    elif args.cmd == "overview-status":
        print(re.sub(r"\[overview.md\]\(overview.md\)", paths.overview(hub_dir), overview_line(hub_dir)))
    elif args.cmd == "suggest":
        print("\n".join(suggestions(hub_dir)) or "nothing to suggest")
    elif args.cmd == "names":
        print("\n".join(names(args.wt, args.ids)))

if __name__ == "__main__": main()
