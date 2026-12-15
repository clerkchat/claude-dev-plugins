#!/usr/bin/env python3
"""Manage a feature's records, kept in the hub worktree's ledger (paths.py feature-dir).

A feature's records are point-in-time documents: brainstorms, designs,
decisions, pieces, plans, and briefs. Each is one Markdown file under
records/ with YAML-like frontmatter, and its id is :<hub branch>:<KIND>-<number>
with a random number (:feat/x:DEC-x7qa4tn), so any record can be cited by id.
Records are ordered by their created time. A command takes an id as typed: any
case, with or without the dash, and a prefix of the number, at least four
characters long, that names one record (dec-x7qa). A record is written once;
afterwards only its status changes, and a revision is a new record that
supersedes it. The ledger's feature.md (paths.py feature-meta) holds the feature's name and summary; after
every change this script rewrites the top-level feature.md (paths.py
feature-md), the current records in one file.

A record may carry an area, a short name for the part of the problem it is
about (auth, delivery). There is no list of areas: they are whatever the records
use, and feature.md groups records by them. The area is a label, not content, so
it can be changed at any time (tag, rename-area).

The hub is the worktree that holds the records: the worktree named on the
`Hub:` line of the workspace manifest (paths.py workspace), or else this worktree.

A guidance record is a rule, kept at one of three scopes that differ in where
its file is stored and in the home its id carries: the feature (the hub's
records, :feat/x:GUIDE-4tn8c5r), this branch (paths.py guidance-dir,
api:feat/x:GUIDE-5s2pd9y), or the repository (its git common directory, for
every branch and worktree, api::GUIDE-k3f9xa2). A branch or repository rule has
no area and needs no feature. new --supersedes, path, discard, reactivate, and
names take a rule id of any scope, and list --type guidance lists all three.

Usage:
  records.py hub WORKTREE
  records.py start WORKTREE "Feature name" [--summary "..."]
  records.py new WORKTREE TYPE "title" [--area A] [--repo R] [--from DEC-x7qa,BRIEF-4tn8] [--supersedes DEC-7qm2]
  records.py new WORKTREE guidance "rule" --scope branch|feature|repo [--from ...] [--supersedes GUIDE-5s2p]
  records.py list WORKTREE [--type T] [--active] [--repo R] [--area A | --area -]
  records.py areas WORKTREE
  records.py tag WORKTREE DEC-x7qa [--area A]    (no --area: feature-wide)
  records.py rename-area WORKTREE OLD NEW
  records.py path WORKTREE DEC-x7qa
  records.py discard WORKTREE DEC-x7qa [--note "..."]
  records.py reactivate WORKTREE DEC-x7qa
  records.py index WORKTREE             rewrite feature.md
  records.py digest WORKTREE            what an overview is written from
  records.py stamp-overview WORKTREE    after writing overview.md
  records.py overview-status WORKTREE
  records.py suggest WORKTREE           roll-up designs, plans, stale overview
  records.py names WORKTREE PLAN-k3f9 S C BRIEF-4tn8.19 BUILD-9bz3 ...   one line per id or code: its short form and its name
  records.py role WORKTREE [--set author|reviewer]   the Role line of the branch notes: author, reviewer, or unset

Record frontmatter:
  ---
  id: :feat/x:DEC-x7qa4tn
  created: 2026-12-01T14:32:05.123Z
  type: decision
  title: Poll export status instead of pushing it over the websocket
  date: 2026-12-01
  repo: api
  branch: feat/x      (a branch or repository rule only: the branch it was recorded on)
  area: delivery
  status: active
  from: :feat/x:STORM-k3f9xa2, this session
  supersedes: :feat/x:DEC-7qm2c0d
  ---
"""

import argparse, datetime, hashlib, json, os, re, sys, time
from typing import NamedTuple
from atomic_files import write_atomic
import config, gitutil, ids, markdown_text, paths, run_files, stores
from ids import CREATED_FORM, order
from loading import load_script, readable
from markdown_text import LIST_RE, body_section, headings, parse, section, table, table_cells, table_rows

TYPES = ids.RECORD_TYPES
RECORD_KINDS = tuple(ids.KIND_OF_TYPE.values())
STATUSES = ("active", "superseded", "discarded")
FIELDS = ("id", "created", "type", "title", "date", "repo", "branch", "area", "status", "from", "supersedes", "superseded_by", "note")


class Scope(NamedTuple):
    """Where a guidance record holds and is stored: the word --scope takes, the
    scope's name, and the home of its rules' ids."""

    word: str
    name: str
    home: str


# Narrowest first: the order rules are listed in.
SCOPES = (Scope("branch", "branch", ids.WORKTREE), Scope("feature", "feature", ids.FEATURE), Scope("repo", "repository", ids.REPOSITORY))
SCOPE_OF_WORD = {scope.word: scope for scope in SCOPES}
SCOPE_OF_HOME = {scope.home: scope for scope in SCOPES}
FEATURE_SCOPE = SCOPE_OF_HOME[ids.FEATURE]


def workspace(worktree):
    """(hub worktree or None, {repo: worktree}) from the workspace manifest."""
    path = paths.workspace(worktree)
    if not os.path.exists(path):
        return None, {}
    text = open(path, encoding="utf-8").read()
    repos = {row["Repo"]: row.get("Worktree", "") for row in table_rows(text) if row.get("Repo")}
    match = re.search(r"^Hub:\s*(\S+)", text, re.M)
    hub = None
    if match:
        hub = repos.get(match.group(1), match.group(1))
    return hub, repos


def workspace_rows(worktree):
    return {name: os.path.realpath(os.path.expanduser(path)) for name, path in workspace(worktree)[1].items()}


def row_named(rows, worktree):
    real = os.path.realpath(worktree)
    return next((name for name, path in rows.items() if path == real), None)


def count_of(amount):
    return amount if isinstance(amount, int) else len(amount)


def plural_s(amount):
    return "" if count_of(amount) == 1 else "s"


def plural(amount, word, say=str, form=None):
    """'3 words' for a count or a sized value; form is the irregular plural."""
    count = count_of(amount)
    return f"{say(count)} {word if count == 1 else form or word + 's'}"


def age(seconds):
    if seconds < 3600:
        return f"{int(seconds // 60)} minutes ago"
    if seconds < 2 * 86400:
        return f"{int(seconds // 3600)} hours ago"
    return f"{int(seconds // 86400)} days ago"


def last_fetch(common):
    fetch_head = os.path.join(common, "FETCH_HEAD")
    if not os.path.exists(fetch_head):
        return None
    mtime = os.path.getmtime(fetch_head)
    return datetime.datetime.fromtimestamp(mtime).strftime("%Y-%m-%d %H:%M"), age(time.time() - mtime)


PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


def plugin_version():
    try:
        with open(os.path.join(PLUGIN_ROOT, ".claude-plugin", "plugin.json"), encoding="utf-8") as f:
            return json.load(f)["version"]
    except Exception:
        return None


def hub(worktree):
    hub_dir, _ = workspace(worktree)
    if hub_dir and not os.path.isdir(hub_dir):
        sys.exit(f"hub worktree {hub_dir} (from {paths.workspace(worktree)}) does not exist")
    return os.path.abspath(hub_dir or worktree)


def started(hub_dir):
    return os.path.exists(paths.feature_meta(hub_dir))


def feature_name(hub):
    with open(paths.feature_meta(hub), encoding="utf-8") as f:
        first = f.readline()
    return (first.strip().split(":", 1) + [""])[1].strip()


def feature_summary(hub):
    with open(paths.feature_meta(hub), encoding="utf-8") as f:
        return body_section(f.read(), "Summary")


def record_file_metas(hub_dir):
    records_dir = paths.records_dir(hub_dir)
    return [parse(os.path.join(records_dir, filename))[0] for filename in stores.md_files(records_dir)]


def record_problem(meta):
    """Why a record file is not read as a record, or None when it is."""
    filename = os.path.basename(meta["path"])
    if not meta.get("id"):
        return f"{filename} has no record header with an id: the body replaced the header records.py new wrote; the body belongs below the header, and this record is left out of the index"
    parsed, rtype = ids.parse(meta["id"]), meta.get("type")
    if not parsed or parsed.parts or rtype not in TYPES or parsed.kind != ids.KIND_OF_TYPE[rtype]:
        return f"{filename} has the id {meta['id']} and the type {rtype or 'none'}: not the id records.py new writes for a record of a type it knows, such as :<branch>:{ids.DEC}-<number> for a decision; this record is left out of the index"
    if not ids.is_created(meta.get("created")):
        return f"{ids.no_created_time(filename, 'among the records')}; this record is left out of the index"
    return None


def records(hub_dir):
    return sorted((meta for meta in record_file_metas(hub_dir) if record_problem(meta) is None), key=order_key)


def order_key(record):
    """The sort key of a record. records() is the one sort by it; every other
    view of the records keeps the order records() returns them in."""
    return order(record["created"], record["id"])


def newer(record, than):
    return order_key(record) > order_key(than)


def made_after(record, time):
    return order_key(record) > order(time, record["id"])


def in_order(path, entries, created_of):
    """A ledger's entries in order, whatever their place in the file at path. An
    entry with no created time has no order, so the read stops there."""
    for entry in entries:
        if not ids.is_created(created_of(entry)):
            sys.exit(f"{path}: {entry['id']} has no Created time in the form {CREATED_FORM}; fix it by hand, nothing was written")
    repeated = next((entry["id"] for i, entry in enumerate(entries) if entry["id"] in ids_of(entries[:i])), None)
    if repeated:
        sys.exit(f"{path}: {repeated} is the id of more than one entry; give each entry its own id by hand, nothing was written")
    return sorted(entries, key=lambda entry: order(created_of(entry), entry["id"]))


def read_ledger(path, entry_re, new_entry, read_line, noun="entry"):
    """The entries of a ledger file in order, read strictly: new_entry makes an
    entry from an entry_re match, and read_line(entry, line) reads a line under
    it, returning False for a line it does not recognize, which stops the read.
    Prose before the first entry is the header."""
    if not os.path.exists(path):
        return []
    entries, cur = [], None
    with open(path, encoding="utf-8") as f:
        lines = f.readlines()
    for number, raw in enumerate(lines, 1):
        line = raw.rstrip("\n")
        if not line.strip():
            continue
        match = entry_re.match(line)
        if match:
            cur = new_entry(match)
            entries.append(cur)
            continue
        if cur is None:
            if line.startswith("#") or not line.startswith((" ", "-")):
                continue
            sys.exit(f"{path}:{number}: unrecognized line before the first {noun}: {line!r}")
        if not read_line(cur, line):
            sys.exit(f"{path}:{number}: unrecognized line in {cur['id']}: {line!r}; fix it by hand, nothing was written")
    return in_order(path, entries, lambda entry: entry["f"].get("Created"))


def ids_of(entries):
    return [entry["id"] for entry in entries]


def ref_order(record_list):
    """A sort key over a canonical id that names a record or one of its parts:
    its record's place in record_list, a record before its parts, and an id whose
    record the list does not hold last, by its text."""
    position = {record["id"]: i for i, record in enumerate(record_list)}

    def key(canonical):
        record = record_for(record_list, canonical)
        if record is None:
            return (1, canonical)
        return (0, position[record["id"]], [int(part.number) for part in ids.parse(canonical).parts])

    return key


def record_file_problems(hub_dir):
    """Why files go unread: a record file with no header, with an id or a created
    time records.py does not write, or with an id another file also uses; and a
    file of the checks directory that is neither a check nor a survey. One message
    per problem."""
    problems, owners = [], []
    for meta in record_file_metas(hub_dir):
        problem = record_problem(meta)
        if problem:
            problems.append(problem)
            continue
        filename = os.path.basename(meta["path"])
        owner = entry_with_id(owners, meta["id"])
        if owner:
            owner["files"].append(filename)
        else:
            owners.append({"id": meta["id"], "files": [filename]})
    problems += [f"{owner['id']} is used by both {' and '.join(owner['files'])}; each record needs its own id" for owner in owners if len(owner["files"]) > 1]
    strays = check_files(hub_dir, records(hub_dir)).strays
    return problems + [
        f"{filename} in the checks directory is neither a check named <record>.{ids.CHECK}-<n>.md for a record of this feature nor a survey whose header holds its {ids.SURVEY} id and created time; it is left out of the checks"
        for filename in strays
    ]


def record_for(record_list, canonical):
    """The record a canonical id names, itself or through one of its parts, or None."""
    return entry_with_id(record_list, ids.top_level(canonical))


def entry_with_id(entries, entry_id):
    return next((entry for entry in entries if entry["id"] == entry_id), None)


def find_entry(entries, text, *kinds):
    """The entry typed text names, read as an id of one of the kinds; exits when
    it names none of the entries or more than one."""
    entry_id = ids.only(text, ids_of(entries), *kinds)
    entry = entry_with_id(entries, entry_id)
    if not entry:
        sys.exit(f"{entry_id} not found")
    if ids_of(entries).count(entry_id) > 1:
        sys.exit(f"{entry_id} is the id of more than one entry; give each its own id by hand")
    return entry


def next_id(worktree, kind):
    """A new id for an entry of a worktree's ledger. It exits when the worktree
    has no row in the config or no branch, so call it before anything is written."""
    return ids.worktree_id(config.repo_of(worktree).name, gitutil.branch_of(worktree), kind, ids.new_number())


def next_feature_id(hub_dir, kind):
    """A new id for an entry of a feature's ledger, under the hub's branch. It
    exits when the hub has no branch, so call it before anything is written."""
    return ids.feature_id(gitutil.branch_of(hub_dir), kind, ids.new_number())


def find(hub_dir, text):
    return find_entry(records(hub_dir), text, *RECORD_KINDS)


RULE_DIRS = {ids.WORKTREE: paths.guidance_dir, ids.REPOSITORY: paths.repo_guidance_dir}


def rule_item_files(worktree, home, repo="", branch=""):
    """The item files of this worktree's branch rules or of its repository's. With
    no slots given, reading them needs no config row and no git repository."""
    return stores.item_files(ids.GUIDE, RULE_DIRS[home](worktree), f"the {SCOPE_OF_HOME[home].name} rules", home, repo, branch)


def feature_rules(hub_dir):
    return [record for record in records(hub_dir) if record.get("type") == "guidance"]


def read_rules(worktree, home):
    """A scope's rules of every status in the order they were made, and one line
    for each other file of its store saying what is wrong with it."""
    if home == ids.FEATURE:
        return stores.Read(feature_rules(hub(worktree)), [])
    return stores.read(rule_item_files(worktree, home))


def read_scopes(worktree, homes=tuple(SCOPE_OF_HOME)):
    """The rules of several scopes as one read, in the order of homes: every scope, narrowest first, when none are given."""
    reads = [read_rules(worktree, home) for home in homes]
    return stores.Read([rule for scope in reads for rule in scope.items], [problem for scope in reads for problem in scope.problems])


def warned_rules(worktree, homes=tuple(SCOPE_OF_HOME)):
    """The rules of read_scopes, with a warning on stderr for each file left out."""
    rules, problems = read_scopes(worktree, homes)
    for problem in problems:
        print(f"warning: {problem}", file=sys.stderr)
    return rules


def branch_and_repository_rules(worktree):
    """The rules of every status that this worktree keeps outside the feature."""
    return warned_rules(worktree, tuple(RULE_DIRS))


def find_with_rules(worktree, text):
    """The record of the feature or the branch or repository rule of this
    worktree that typed text names, with no scope searched first."""
    return find_entry(records(hub(worktree)) + branch_and_repository_rules(worktree), text, *RECORD_KINDS)


def set_fields(record, **fields):
    meta, body = parse(record["path"])
    for key, value in fields.items():
        if value is None:
            meta.pop(key, None)
        else:
            meta[key] = value
    write_atomic(record["path"], markdown_text.render(meta, body, FIELDS))


DESIGN_CHECK, SURVEY = "design check", "survey"
OPEN_ITEMS = {DESIGN_CHECK: "design questions", SURVEY: "survey items"}
BLANK_LINE = r"\n[ \t\r]*\n"
SENTENCE_END = rf"(?:\.\s|\.$|{BLANK_LINE}|\Z)"
IN_PARAGRAPH = r"(?:.|\n(?![ \t\r]*\n))*?"
HEADER_LINES = (
    (SURVEY, rf"^Surveyed [^:]*:{IN_PARAGRAPH}\bFor:\s*({IN_PARAGRAPH}){SENTENCE_END}"),
    (DESIGN_CHECK, rf"^Checked [^:]*:\s*({IN_PARAGRAPH}){SENTENCE_END}"),
)


def check_header(text, check_id="", known=()):
    parsed = ids.parse(check_id)
    named_kind = SURVEY if parsed and parsed.kind == ids.SURVEY else None
    for kind, line in HEADER_LINES:
        if named_kind and kind != named_kind:
            continue
        match = re.search(line, text, re.M)
        if match:
            return kind, ids.cited(match.group(1), known, *RECORD_KINDS)
    return named_kind or DESIGN_CHECK, []


def survey_target(text):
    match = re.search(r"^# Survey:\s*(.+)$", text, re.M)
    return match.group(1).strip() if match else "unnamed target"


def check_gloss(hub_dir, check_id, number, whole, item):
    path = check_path(hub_dir, check_id)
    if not os.path.exists(path):
        return None
    if number is None:
        return whole(path)
    found = question_in(path, number)
    return item(path, found["text"]) if found else None


def records_cell(check):
    return ", ".join(check["records"]) or ("paths" if check["kind"] == SURVEY else "")


QUESTION = rf"{ids.Q}-\d+"


def question_id(number):
    return f"{ids.Q}-{number}"


def question_number(text):
    """The number of a question typed as Q-3, q3, or 3, or None for any other text."""
    match = re.fullmatch(rf"(?:{ids.Q}-?)?(\d+)", text, re.I)
    return int(match.group(1)) if match else None


def question_ref(check_id, question):
    return ids.part(check_id, question_number(question), ids.Q)


def question_in(path, number):
    return entry_with_id(items_mod().read(path), question_id(number))


def check_of_file(filename, record_ids):
    """The id of the check a file of the checks directory holds: the record of
    record_ids with the local name the file starts with, and the check's number.
    None for any other file."""
    local_name = ids.check_from_file(filename)
    found = ids.resolve(local_name, record_ids) if local_name else []
    return found[0] if len(found) == 1 and ids.part_kinds(ids.parse(found[0])) == ids.CHECK_PARTS else None


def is_survey(meta):
    """Whether a file of the checks directory is a survey: its header holds a
    SURVEY id and a created time, and the file is named after the id."""
    parsed = ids.parse(meta.get("id", ""))
    return (
        bool(parsed)
        and parsed.kind == ids.SURVEY
        and not parsed.parts
        and ids.is_created(meta.get("created"))
        and os.path.basename(meta["path"]) == ids.check_file(ids.local(meta["id"]))
    )


class CheckFiles(NamedTuple):
    ids: list
    strays: list


def check_files(hub_dir, record_list):
    """The ids of the checks directory's files, the checks of records first by
    ref_order and the surveys after them in their own order, and the names of
    the .md files that are neither."""
    checks_dir = paths.checks_dir(hub_dir)
    known = ids_of(record_list)
    of_records, surveys, strays = [], [], []
    for filename in stores.md_files(checks_dir):
        check_id = check_of_file(filename, known)
        meta = parse(os.path.join(checks_dir, filename))[0]
        if check_id:
            of_records.append(check_id)
        elif is_survey(meta):
            surveys.append(meta)
        else:
            strays.append(filename)
    return CheckFiles(sorted(of_records, key=ref_order(record_list)) + ids_of(sorted(surveys, key=order_key)), strays)


def checks(hub_dir):
    record_list = records(hub_dir)
    known = ids_of(record_list)
    out = []
    for check_id in check_files(hub_dir, record_list).ids:
        path = check_path(hub_dir, check_id)
        kind, named = check_header(open(path, encoding="utf-8").read(), check_id, known)
        every = items_mod().read(path)
        n_open = len(items_mod().not_done(every))
        out.append({"name": check_id, "kind": kind, "records": named, "open": n_open, "closed": len(every) - n_open})
    return out


def open_check_items(hub_dir, name):
    return items_mod().not_done(items_mod().read(check_path(hub_dir, name)))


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


def settle_refs(check, question_ids):
    return [question_ref(check["name"], question) for question in question_ids]


def check_path(hub_dir, check_id):
    return os.path.join(paths.checks_dir(hub_dir), ids.check_file(ids.local(check_id)))


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower())[:50].strip("-") or "untitled"


GIST_SECTION = {"decision": "Decision", "guidance": "Rule", "brief": "Goal", "design": "Shape", "brainstorm": "Leaning"}
TYPE_ORDER = ("guidance", "design", "pieces", "plan", "brief", "decision", "brainstorm")


def first_sentences(para, at_least=40):
    """Sentences from the start until at least `at_least` characters. Periods
    inside code spans and in e.g., i.e., etc., and vs. do not end a sentence."""
    spans = []

    def hide(match):
        spans.append(match.group(0))
        return f"\x00{len(spans) - 1}\x00"

    sentence_text = re.sub(r"`[^`]*`", hide, para)
    sentence_text = re.sub(r"\b(e\.g|i\.e|etc|vs|cf)\.", lambda match: match.group(0).replace(".", "\x01"), sentence_text)
    parts = re.split(r"(?<=[.!?])\s+", sentence_text)
    out = ""
    for part in parts:
        out = (out + " " + part).strip()
        if len(out) >= at_least:
            break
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
        if not lines:
            continue
        if LIST_RE.match(lines[0]):
            item = [LIST_RE.sub("", lines[0])]
            for line in lines[1:]:
                if LIST_RE.match(line):
                    break
                item.append(line.strip())
            blocks.append(" ".join(item))
        else:
            blocks.append(" ".join(line.strip() for line in lines))
        if len(blocks) == 2:
            break
    if not blocks:
        return ""
    para = re.sub(r"\s+", " ", blocks[0]).strip()
    para = para if para.endswith(":") else first_sentences(para)
    if para.endswith(":") and len(blocks) > 1:
        para += " " + first_sentences(re.sub(r"\s+", " ", blocks[1]).strip())
    if len(para) > limit:
        para = para[:limit].rsplit(" ", 1)[0].rstrip(",;:") + " …"
    return para


def type_rank(record):
    return TYPE_ORDER.index(record["type"]) if record.get("type") in TYPE_ORDER else len(TYPE_ORDER)


def ordered(record_list):
    """By type, each type in the order record_list holds, as records() gives it."""
    return sorted(record_list, key=type_rank)


STAMP = re.compile(r"^Generated (\S+) \(basis ([0-9a-f]+)\)\.", re.M)


def overview_due(record_list):
    return len(record_list) >= 5


def overview_state(hub_dir):
    """(the time of the stamp or None, basis in the file or None, current basis, ids made since)."""
    record_list = records(hub_dir)
    basis = basis_of(record_list)
    path = paths.overview(hub_dir)
    match = STAMP.search(open(path, encoding="utf-8").read(600)) if os.path.exists(path) else None
    if not match or not ids.is_created(match.group(1)):
        return None, None, basis, ids_of(record_list)
    stamped = match.group(1)
    return stamped, match.group(2), basis, [record["id"] for record in record_list if made_after(record, stamped)]


def basis_of(record_list):
    key = "|".join(f"{record['id']}:{record.get('status', '')}:{record.get('area', '')}:{record.get('title', '')}" for record in record_list)
    return hashlib.sha1(key.encode()).hexdigest()[:10]


def overview_line(hub_dir):
    stamped, old, basis, added = overview_state(hub_dir)
    if stamped is None:
        missing = not os.path.exists(paths.overview(hub_dir))
        return ("No overview yet" if missing else "The overview has no stamp") + '; say "refresh the overview".'
    if old == basis:
        return f"Overview: [overview.md](overview.md), current (stamped {stamped})."
    since = f"; {', '.join(added)} came after" if added else "; statuses or areas changed since"
    return f'Overview: [overview.md](overview.md), stale (stamped {stamped}{since}); say "refresh the overview".'


def overview_stale(hub_dir):
    if not overview_due(records(hub_dir)):
        return False
    stamped, old, basis, added = overview_state(hub_dir)
    return stamped is None or old != basis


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
        if FENCE_RE.match(line):
            fenced = not fenced
        elif not fenced:
            line = re.sub(r"^#{1,6}(?=[ \t]|$)", lambda match: "#" * min(6, len(match.group(0)) + levels), line)
        out.append(line)
    return "\n".join(out)


def fate(record):
    if record.get("superseded_by"):
        return f"superseded by {record['superseded_by']}"
    if record.get("status") == "discarded" and record.get("note"):
        return f"discarded: {record['note']}"
    return record.get("status", "")


def concatenate(hub_dir, worktree):
    if not started(hub_dir):
        return
    out_path = paths.feature_md(hub_dir)
    here = os.path.dirname(out_path)
    record_list = records(hub_dir)
    groups = [(area, ordered(grp)) for area, grp in by_area([record for record in record_list if record.get("status") not in PAST])]
    current = [record for _, grp in groups for record in grp]
    past = [record for record in record_list if record.get("status") in PAST]
    rows = [f"# Feature: {feature_name(hub_dir)}", "", GENERATED, "", "## Summary", "", feature_summary(hub_dir) or "None yet.", "", "## Contents", ""]
    if overview_due(record_list):
        rows += [overview_line(hub_dir), ""]
    rows += [f"- {record['id']}: {record.get('title', '')}" for record in current] or ["No active records." if record_list else "None yet."]
    rows.append("")
    parked = backlog_mod().feature_ideas(worktree)
    if parked:
        rows += ["## Ideas", "", f"Parked, {len(parked)}, in the backlog; `backlog.py list <worktree> --parked --full` shows them with why and when.", ""]
        rows += [f"- **{item['id']}**{' (' + item['area'] + ')' if item.get('area') else ''}: {item.get('title', '')}" for item in parked] + [""]
    check_list = checks(hub_dir)
    if check_list:
        check_rows = [
            [f"[{check['name']}]({os.path.relpath(check_path(hub_dir, check['name']), here)})", records_cell(check), str(check["open"]), str(check["closed"])]
            for check in check_list
        ]
        rows += ["## Checks", "", *table(["Check", "Records", "Open", "Closed"], check_rows), ""]
    for area, grp in groups:
        rows += [f"## {area}", ""]
        for record in grp:
            rows += [demoted(parse(record["path"])[1].strip()), ""]
    if past:
        rows += ["## Superseded and discarded", ""]
        rows += [f"- {record['id']}: [{record.get('title', '')}]({os.path.relpath(record['path'], here)}), {fate(record)}" for record in past] + [""]
    write_atomic(out_path, "\n".join(rows).rstrip("\n") + "\n")


class StatedRole(NamedTuple):
    lines: tuple
    value: str


class BranchNotes(NamedTuple):
    preamble: str
    sections: dict


NOTES_TITLE = "# Branch notes\n"
FIRST_SECTION = re.compile(r"^## ", re.M)
ROLE_KEY = r"^[ \t]*(?:[-*][ \t]+)?\**role\**:\**"
ROLE_LINE = re.compile(ROLE_KEY + r"(.*)$", re.M | re.I)
ROLE_LINE_WITH_BREAK = re.compile(ROLE_KEY + r".*\n?", re.M | re.I)
AUTHOR, REVIEWER, UNSET = "author", "reviewer", "unset"
DISAGREE = "disagree"
ROLES = (AUTHOR, REVIEWER)


def preamble_of(text):
    found = FIRST_SECTION.search(text)
    return text[: found.start()] if found else text


def read_branch_notes(worktree):
    """The branch notes split into the text above the first `##` and the `##` sections by heading; None when there are no notes."""
    path = paths.notes(worktree)
    if not os.path.exists(path):
        return None
    text = open(path, encoding="utf-8").read()
    return BranchNotes(preamble_of(text).strip(), dict(headings(text, "##")))


def stated_role(notes):
    """The Role lines above the notes' first section, as written; None when there are no notes or no such line. Its value is the first line's, in lower case, or DISAGREE when the lines differ."""
    found = list(ROLE_LINE.finditer(notes.preamble)) if notes else []
    if not found:
        return None
    values = {match.group(1).strip().lower() for match in found}
    value = values.pop() if len(values) == 1 else DISAGREE
    return StatedRole(tuple(match.group(0).strip() for match in found), value)


def role_problem(stated):
    if stated.value == DISAGREE:
        return f"the branch notes' Role lines disagree: {' and '.join(f'`{line}`' for line in stated.lines)}"
    return f"the branch notes' line `{stated.lines[0]}` names neither {AUTHOR} nor {REVIEWER}"


def role(worktree):
    """The branch's role: AUTHOR or REVIEWER as its Role lines say, UNSET without one; exits naming the lines when they say anything else or disagree."""
    stated = stated_role(read_branch_notes(worktree))
    if stated is None:
        return UNSET
    if stated.value not in ROLES:
        sys.exit(role_problem(stated))
    return stated.value


def with_role(text, value):
    """The notes text with exactly one Role line, saying value: the first one above the first section replaced and any others dropped, else inserted under the title."""
    line = f"Role: {value}"
    preamble = preamble_of(text)
    first = ROLE_LINE.search(preamble)
    if first:
        return preamble[: first.start()] + line + ROLE_LINE_WITH_BREAK.sub("", preamble[first.end() :]) + text[len(preamble) :]
    title = re.match(r"# .*(?:\n|\Z)", preamble)
    head, tail = (f"{title.group(0).rstrip()}\n\n", text[title.end() :]) if title else ("", text)
    return f"{head}{line}\n" + ("\n" if tail and not tail.startswith("\n") else "") + tail


def set_role(worktree, value):
    path = paths.notes(worktree)
    if not os.path.exists(path):
        paths.ensure(worktree)
    write_atomic(path, with_role(run_files.read_text(path, NOTES_TITLE, strip=False), value))


def purpose_of(notes):
    """The Purpose of read branch notes: "" when they have none, None when there are no notes."""
    return None if notes is None else notes.sections.get("Purpose", "")


def branch_purpose(worktree):
    """The branch's Purpose: "" when the notes have none, None when there are no notes."""
    return purpose_of(read_branch_notes(worktree))


def leftover_guidance(worktree, notes):
    """The problem with branch notes that still hold `###` rules under `## Guidance`, which agents no longer read; None when they hold none."""
    leftover = re.findall(r"^### .+$", notes.sections.get("Guidance", ""), re.M) if notes else []
    if not leftover:
        return None
    return (
        f"{os.path.relpath(paths.notes(worktree), worktree)} has a Guidance section with {plural(len(leftover), 'rule')}. Agents no longer read it;"
        f' record each as a branch rule (records.py new <worktree> guidance "<rule>" --scope branch) and delete the section'
    )


REVIEW_SKILL = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "skills", "review")
TRACKING = os.path.join(REVIEW_SKILL, "tracking.md")
ROUTING = os.path.join(REVIEW_SKILL, "routing.md")


class PlainName(NamedTuple):
    phrase: str
    description: str


def read_plain_names(path):
    if not path or not os.path.exists(path):
        return {}
    rows = table_rows(section(open(path, encoding="utf-8").read(), "Plain names"))
    return {row["Lens"].strip("`"): PlainName(row.get("Say it as", ""), row.get("Described as", "")) for row in rows if row.get("Lens")}


def phrase_of(names, lens):
    return names[lens].phrase if lens in names else lens.replace("-", " ")


def phrases(names, lenses):
    return ", ".join(phrase_of(names, lens) for lens in lenses)


def joined(words):
    return " and ".join(words) if len(words) < 3 else ", ".join(words[:-1]) + ", and " + words[-1]


def numbered(body):
    return {int(re.match(r"\d+", text).group(0)): text.strip() for text in re.split(r"^(?=\d+\.\s)", body, flags=re.M)[1:]}


def plan_steps(record):
    return numbered(parse(record["path"])[1].split("\n## ", 1)[0])


def misplaced_steps(record):
    """Why a plan with no readable steps has none: its numbered steps sit under a
    `## ` heading, which plan_steps does not read. None when the plan has steps or none at all."""
    if plan_steps(record):
        return None
    under_heading = parse(record["path"])[1].partition("\n## ")[2]
    if not numbered(under_heading):
        return None
    return f"plan {record['id']} has numbered steps under a '## ' heading; steps are read only directly under the title, before the first '## ' heading"


def plan_step(hub_dir, step):
    """(the plan a canonical step id names, the step's text), each None when the hub has none."""
    record = record_for(records(hub_dir), step) if ids.step_number(step) is not None else None
    plan = record if record and record.get("type") == "plan" else None
    return plan, plan_steps(plan).get(ids.step_number(step)) if plan else None


def plan_pieces(hub_dir):
    """{code: name} of the plan's pieces, from the overview's Plan table, whose
    first column starts with the piece's code ("C core harness")."""
    path = paths.overview(hub_dir)
    if not os.path.exists(path):
        return {}
    out = {}
    for line in section(open(path, encoding="utf-8").read(), "Plan").splitlines():
        cells = table_cells(line) if line.strip().startswith("|") else []
        match = re.match(r"^([A-Z][A-Z0-9]{0,3})\s+(.+)$", cells[0]) if cells else None
        if match and match.group(1) != "Piece":
            out[match.group(1)] = re.sub(r"`", "", match.group(2)).strip()
    return out


class Lookup(NamedTuple):
    hub_dir: str
    here: str
    slots: tuple
    record_list: list
    known: frozenset


def titled(noun, record):
    return f"{noun}: {record.get('title')}" + ("" if record.get("status") in ("active", "") else f" ({record.get('status')})")


def gloss_record(lookup, canonical, parsed):
    record = entry_with_id(lookup.record_list, canonical)
    return titled(record.get("type"), record) if record else None


def gloss_ref(lookup, canonical, parsed):
    build_script = load_script("build.py")
    rid, number = ids.top_level(canonical), ids.last_number(parsed)
    _, items = build_script.spec_requirements(lookup.hub_dir, rid)
    _, step = plan_step(lookup.hub_dir, canonical)
    if items and number in items:
        return f"requirement of {rid}: {build_script.label(items[number])}"
    if step is not None:
        return f"step {number} of plan {rid}: {build_script.step_piece(step)}"


def gloss_check(lookup, canonical, parsed):
    rid = ids.top_level(canonical)
    question = ids.last_number(parsed) if ids.part_kinds(parsed) == ids.CHECK_QUESTION_PARTS else None
    return check_gloss(
        lookup.hub_dir,
        ids.part(rid, parsed.parts[0].number, ids.CHECK),
        question,
        lambda _: f"design check of {rid}",
        lambda _, text: f"design question: {text}",
    )


GLOSS_BY_PARTS = {(): gloss_record, ids.STEP_PARTS: gloss_ref, ids.CHECK_PARTS: gloss_check, ids.CHECK_QUESTION_PARTS: gloss_check}


def gloss_of_record(lookup, canonical, parsed):
    gloss_parts = GLOSS_BY_PARTS.get(ids.part_kinds(parsed))
    return gloss_parts(lookup, canonical, parsed) if gloss_parts else None


def gloss_survey(lookup, canonical, parsed):
    if ids.part_kinds(parsed) not in ((), ids.SURVEY_QUESTION_PARTS):
        return None
    question = ids.last_number(parsed) if parsed.parts else None
    survey_of = lambda file_path: f"survey of {survey_target(open(file_path, encoding='utf-8').read())}"
    return check_gloss(
        lookup.hub_dir, ids.top_level(canonical), question, survey_of, lambda file_path, text: f"item {question} of {survey_of(file_path)}: {text}"
    )


def gloss_rule(lookup, canonical, parsed):
    """A rule's name by the home of its id: a feature rule's as any record's, and
    a branch or repository rule's from this worktree's own stores."""
    if parsed.home == ids.FEATURE:
        return gloss_of_record(lookup, canonical, parsed)
    if parsed.parts or parsed.home not in RULE_DIRS:
        return None
    rule, _ = stores.found(rule_item_files(lookup.here, parsed.home), canonical)
    return titled(f"{SCOPE_OF_HOME[parsed.home].name} rule", rule) if rule else None


def ledger_home(lookup, parsed):
    """The worktree whose ledger holds an entry: the worktree of the feature whose
    repository and branch are the id's, else the workspace row of the id's
    repository, or None."""
    slots = (parsed.repo, parsed.branch)
    if slots == lookup.slots:
        return lookup.here
    same = next((worktree for worktree in feature_worktrees(lookup.here) if readable(slots_of, worktree) == slots), None)
    return same or workspace_rows(lookup.here).get(parsed.repo)


def ledger_entry(lookup, canonical, parsed, read, path_of=lambda worktree: worktree):
    home = ledger_home(lookup, parsed)
    return entry_with_id(readable(read, path_of(home)), canonical) if home else None


def gloss_build(lookup, canonical, parsed):
    entry = ledger_entry(lookup, canonical, parsed, load_script("build.py").log_entries)
    if not entry:
        return None
    if parsed.kind == ids.MILE:
        prefix = "milestone: "
    elif entry["f"].get("Record"):
        prefix = f"handoff for {entry['f']['Record']}: "
    else:
        prefix = "handoff: "
    return prefix + entry["title"]


def gloss_pass(lookup, canonical, parsed):
    entry = ledger_entry(lookup, canonical, parsed, load_script("passes.py").read, paths.passes)
    if entry:
        return f"pass: {entry['title']}"


def gloss_deferred(lookup, canonical, parsed):
    entry = ledger_entry(lookup, canonical, parsed, load_script("deferred.py").read, paths.deferred)
    if entry:
        return f"deferred item: {entry['text']}"


def gloss_finding(lookup, canonical, parsed):
    if parsed.parts:
        return None
    title = run_files.finding_title(feature_worktrees(lookup.here), canonical)
    return f"finding: {title}" if title else None


def gloss_backlog(lookup, canonical, parsed):
    if parsed.parts:
        return None
    backlog_script = backlog_mod()
    _, item = backlog_script.load(lookup.here, canonical)
    return f"{backlog_script.kind_name(item)} ({item.get('status', '')}): {item.get('title', '')}"


GLOSS_BY_KIND = {
    **{kind: gloss_of_record for kind in RECORD_KINDS},
    ids.GUIDE: gloss_rule,
    ids.SURVEY: gloss_survey,
    ids.BUILD: gloss_build,
    ids.MILE: gloss_build,
    ids.PASS: gloss_pass,
    ids.DEFER: gloss_deferred,
    ids.BL: gloss_backlog,
    ids.F: gloss_finding,
}


class Named(NamedTuple):
    token: str
    found: list
    name: str | None


def name_of(lookup, pieces, raw):
    token = raw.strip().rstrip(",.;:")
    found = [canonical for canonical in ids.resolve(token, lookup.known) if ids.top_level(canonical) in lookup.known]
    parsed = ids.parse(found[0]) if len(found) == 1 else None
    gloss_kind = GLOSS_BY_KIND.get(parsed.kind) if parsed else None
    name = None
    try:
        if gloss_kind:
            name = gloss_kind(lookup, found[0], parsed)
    except SystemExit:
        pass
    if name is None and token in pieces:
        name = f"plan piece: {pieces[token]}"
    if name is None and not found:
        found, name = stored_name_of(lookup, token)
    return Named(token, found, name or None)


def stored_name_of(lookup, token):
    """The id and the name a field stored for an id of another worktree, from the
    token "<id> (<name>)" taken whole, for when that worktree's ledger is gone."""
    stored = re.fullmatch(rf"({ids.pattern()}) \((.+)\)", token)
    if not stored or not elsewhere(lookup.slots, stored[1]):
        return [], None
    return [stored[1]], stored[2]


def title_in(name):
    """What a name says after its kind: "Poll export status" of "decision: Poll export status"."""
    return name.partition(": ")[2] or name


LEDGERS = (("build.py", paths.build_log), ("passes.py", paths.passes), ("deferred.py", paths.deferred))


def feature_worktrees(worktree):
    """This worktree, then the hub and each worktree the workspace's rows name, once each."""
    here = os.path.realpath(worktree)
    return list(dict.fromkeys((here, os.path.realpath(hub(worktree)), *workspace_rows(worktree).values())))


def feature_ids(worktree):
    """The canonical top-level ids of the reader's feature: the hub's records and
    surveys; the build log, pass log, and deferred list of this worktree, of the
    hub, and of each worktree the workspace's rows name; and the backlog ids of
    the feature's stores; the finding ids of the runs of those worktrees; and this
    worktree's branch and repository rules. Only this worktree's own ledgers stop
    the read."""
    hub_dir = hub(worktree)
    record_list = records(hub_dir)
    surveys = [check_id for check_id in check_files(hub_dir, record_list).ids if not ids.parse(check_id).parts]
    readers = [(load_script(script).read, path_of) for script, path_of in LEDGERS]
    here, *others = feature_worktrees(worktree)
    entries = [entry for read, path_of in readers for entry in read(path_of(worktree))]
    entries += [entry for other in others for read, path_of in readers for entry in readable(read, path_of(other))]
    findings = [finding for path in (here, *others) for finding in readable(run_files.finding_ids_in_runs, path)]
    backlog_script = backlog_mod()
    rules = branch_and_repository_rules(worktree)
    return ids_of(record_list) + surveys + ids_of(entries) + backlog_script.known_ids(backlog_script.feature_stores(worktree)) + findings + ids_of(rules)


def report_shortener(worktree, finding_ids):
    """How a report shows a finding id: short among the feature ids of worktree
    and finding_ids, or whole when the feature ids cannot be gathered."""
    try:
        known = [*feature_ids(worktree), *finding_ids] if worktree else None
    except (SystemExit, OSError):
        known = None
    return (lambda finding: finding) if known is None else (lambda finding: ids.short(finding, known))


def stored_id(worktree, text, known, with_every_name=False):
    """Typed text as a field stores it: the one id of known it names, or the text
    as typed when it names none. Text that names several exits listing them, and
    so does an id typed too short to name one. An id of another worktree is
    stored with its name, so the citation stays readable once that worktree is
    gone; with_every_name stores every id so, for a file that outlives this
    worktree and its feature too."""
    if not ids.resolve(text, known):
        refusal = ids.short_prefix_refusal(text, *ids.KINDS)
        if refusal:
            sys.exit(refusal)
        return text
    found = ids.only(text, known)
    name = names(worktree, [found], known)[0].name if with_every_name or elsewhere(slots_of(worktree), found) else None
    return with_name(found, title_in(name)) if name else found


def comma_list(text):
    return [name.strip() for name in (text or "").split(",") if name.strip()]


def stored_ids(worktree, texts, with_every_name=False):
    """Each typed text as stored_id stores it. The feature's ids are read only
    when a text could name an id, so plain text such as "this session" needs no
    hub."""
    known = feature_ids(worktree) if any(ids.TYPED.fullmatch(text) for text in texts) else ()
    return [stored_id(worktree, text, known, with_every_name) for text in texts]


def with_name(canonical, title):
    """A citation as a field stores it with the cited id's name."""
    return f"{canonical} ({title})"


def slots_of(worktree):
    """(repository, branch) of a worktree: the slots of the ids its ledgers write."""
    return config.repo_of(worktree).name, gitutil.branch_of(worktree)


def elsewhere(slots, canonical):
    """Whether a canonical id, cited from the worktree with slots, is an entry of
    another worktree's ledger or runs."""
    parsed = ids.parse(canonical)
    return parsed.home == ids.WORKTREE and (parsed.repo, parsed.branch) != slots


def names(worktree, wanted, known):
    """One Named per wanted token: the token, the ids of known it names, and its
    name, which is None unless it names one id that has one."""
    hub_dir = hub(worktree)
    lookup = Lookup(hub_dir, os.path.abspath(worktree), slots_of(worktree), records(hub_dir), frozenset(known))
    pieces = plan_pieces(hub_dir)
    return [name_of(lookup, pieces, raw) for raw in wanted]


def name_line(entry, known):
    """A line of the names command: the short form and the name, the ids a token
    names when it names several, or unknown."""
    if len(entry.found) > 1:
        return f"{entry.token}: more than one id: {' or '.join(sorted(entry.found))}"
    if entry.name is None:
        return f"{entry.token}: unknown"
    return f"{ids.short(entry.found[0], known) if entry.found else entry.token}: {shorten(entry.name, known)}"


ID_RE = re.compile(rf"({ids.prose_pattern()})('s)?")


def cut(text, limit):
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"


class Gloss(NamedTuple):
    after_mention: str
    title: str
    after_list_item: str


NO_GLOSS = Gloss("", "", "")


def canonical_mentions(matches, known):
    """{mention: the canonical id it cites} for the id matches that cite one of known."""
    canonical_of = {}
    for mention in dict.fromkeys(match.group(1) for match in matches):
        cited = ids.cited(mention, known)
        if cited:
            canonical_of[mention] = cited[0]
    return canonical_of


def gloss_names(worktree, canonicals, known, limit):
    """{canonical: Gloss} for each of the ids that has a name."""
    glosses = {}
    for entry in names(worktree, canonicals, known) if canonicals else []:
        if entry.name is None:
            continue
        name = shorten(entry.name, known)
        glosses[entry.token] = Gloss(cut(name, limit), name.partition(": ")[2][:20], cut(title_in(name), limit))
    return glosses


def line_around(text, match):
    return text[: match.start()].rsplit("\n", 1)[-1], text[match.end() :].split("\n", 1)[0]


def already_glossed(text, match, title):
    before, after = text[: match.start()], text[match.end() :]
    named = title and after.lstrip(":").startswith(" " + title)
    return named or (after.startswith(" (") and not after.startswith(" (new)")) or (before.endswith("(") and after.startswith(")"))


def in_quotes(text, match):
    before, _ = line_around(text, match)
    return before.count('"') % 2 == 1 or before.count("`") % 2 == 1


def is_list_item(text, match):
    before, after = line_around(text, match)
    return re.fullmatch(r"\s*- ", before) and not after


def is_table_cell(text, match):
    before, after = line_around(text, match)
    return before.rstrip().endswith("|") and after.lstrip().startswith("|")


def gloss(worktree, text, known, limit=50):
    """The text with every id it cites in its short form and each one's first
    plain mention followed by its short name, so text shown to the user never
    leaves an id bare. An id already glossed ("<id> (the chunk plan)", "the
    chunk plan (<id>)") stays as it is, and so do its later mentions and ids
    inside quotes, which are things to type. An id that is the whole of a list
    item ("- <id>") is followed by its title every time, as "- <id>: <title>", and
    an id that is the whole of a table cell stays bare, since its row names it."""
    found = list(ID_RE.finditer(text))
    canonical_of = canonical_mentions(found, known)
    glosses = gloss_names(worktree, list(dict.fromkeys(canonical_of.values())), known, limit)
    done = {
        canonical_of[match.group(1)]
        for match in found
        if match.group(1) in canonical_of and already_glossed(text, match, glosses.get(canonical_of[match.group(1)], NO_GLOSS).title)
    }

    def sub(match):
        canonical = canonical_of.get(match.group(1))
        if canonical is None:
            return match.group(0)
        shown = ids.short(canonical, known) + (match.group(2) or "")
        if canonical not in glosses or in_quotes(text, match) or is_table_cell(text, match):
            return shown
        if is_list_item(text, match):
            done.add(canonical)
            return f"{shown}: {glosses[canonical].after_list_item}"
        if canonical in done:
            return shown
        done.add(canonical)
        return f"{shown} ({glosses[canonical].after_mention})"

    return ID_RE.sub(sub, text)


def shorten(text, known):
    """The text with every canonical id in it in its short form among known,
    the feature ids."""
    return re.sub(ids.pattern(), lambda match: ids.short(match.group(0), known), text)


def displayed(worktree, text):
    """The text as shown to the user: every id it cites short and named."""
    return gloss(worktree, text, feature_ids(worktree))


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
    """Records worth writing: roll-up designs and plans."""
    record_list = records(hub_dir)
    live = [record for record in record_list if record.get("status") == "active"]
    out = []
    for area, decs, newest, later in area_designs(record_list):
        name = area or "the feature-wide records"
        if len(decs) >= 3 and not newest:
            out.append(f"{name}: {len(decs)} active decisions and no design; roll them up into a design that cites them.")
        elif newest:
            cited = set(ids.cited(parse(newest["path"])[1], ids_of(record_list)))
            uncited = [record["id"] for record in later if record["id"] not in cited]
            if len(uncited) >= 3:
                out.append(
                    f"{name}: design {newest['id']} predates {len(uncited)} active decisions ({', '.join(uncited)}); supersede it with one that includes them."
                )
    plans = [record for record in live if record.get("type") in ("plan", "pieces")]
    planlike = [
        record
        for record in live
        if record.get("type") == "decision"
        and re.search(r"\b(chunks|ordering|order of|sequenc\w*|dependencies|phases|milestones|pieces|plan|roadmap|breakdown)\b", record.get("title", ""), re.I)
    ]
    if not plans:
        if planlike:
            cited = ", ".join(record["id"] for record in planlike)
            out.append(
                f"No plan yet, but {cited} set pieces or their order; file a plan (or pieces) record from {'them' if len(planlike) > 1 else 'it'}, so the order of work has one home."
            )
        if not planlike and (len({record.get("area", "") for record in live}) > 2 or len(live) >= 10):
            out.append("No plan or pieces record yet; write one for the order of work.")
    return out


def built_specs(rows):
    return {row.spec for row in rows if (row.items or row.dropped) and row.done >= set(row.items)}


class Built(NamedTuple):
    specs: set
    records: dict
    unread: list


def commits_by_record(build_script, entries, record_list):
    found = build_script.built_records(entries)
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
    for repo, worktree in [(hub_repo, os.path.realpath(hub_dir)), *repos.items()]:
        repo_at.setdefault(worktree, repo)
    for worktree, repo in repo_at.items():
        if not os.path.isdir(worktree) or not os.access(worktree, os.R_OK | os.X_OK):
            built.unread.append(repo)
            lines.append(f"{repo}: (worktree {worktree} {'cannot be read' if os.path.isdir(worktree) else 'does not exist'}; its build log is not counted)")
            continue
        if not os.path.exists(paths.build_log(worktree)):
            continue
        try:
            entries = build_script.log_entries(worktree)
            rows = build_script.progress(worktree, entries)
        except (SystemExit, OSError) as e:
            built.unread.append(repo)
            lines.append(f"{repo}: (build log unreadable: {e})")
            continue
        lines += [f"{repo}: {line}" for line in build_script.progress_lines(rows)]
        built.specs.update(built_specs(rows))
        mine = commits_by_record(build_script, entries, record_list)
        if mine:
            direct.append(f"{repo}: records built directly: {cited(mine)}")
        for ref, commits in mine.items():
            built.records.setdefault(ref, []).extend(commits)
    lines += direct + plan_lines(hub_dir, built, hub_repo)
    return lines or ["nothing built yet"], built


def successor(recs, rid):
    seen = set()
    while rid not in seen and recs.get(rid, {}).get("status") == "superseded" and recs[rid].get("superseded_by"):
        seen.add(rid)
        rid = recs[rid]["superseded_by"]
    return rid


def step_built(build_script, ref, text, built, recs, known):
    named = [successor(recs, mention) for mention in ids.cited(build_script.step_piece(text), known, *RECORD_KINDS) if mention == ids.top_level(mention)]
    return ref in built.records or (bool(named) and all(named_ref in built.specs or named_ref in built.records for named_ref in named))


def steps_built(hub_dir, record, built):
    build_script = load_script("build.py")
    recs = {record["id"]: record for record in records(hub_dir)}
    steps = plan_steps(record)
    known = list(recs)
    return [number for number, text in steps.items() if step_built(build_script, ids.part(record["id"], number), text, built, recs, known)], len(steps)


def plan_lines(hub_dir, built, repo):
    out = []
    for record in records(hub_dir):
        if record.get("type") != "plan" or record.get("status") != "active":
            continue
        done, _ = steps_built(hub_dir, record, built)
        if done:
            out.append(f"{record.get('repo') or repo}: {record['id']} steps built: {', '.join(map(str, done))}")
    return out


def built_mark(hub_dir, record, built):
    if record["type"] not in load_script("build.py").BUILDABLE:
        return ""
    unproven = "unknown" if built.unread else "no"
    if record["type"] == "brief":
        return f"; built: {'yes' if record['id'] in built.specs else unproven}"
    if record["type"] == "decision":
        commits = built.records.get(record["id"])
        return f"; built: yes ({', '.join(commits)})" if commits else f"; built: {unproven}"
    done, total = steps_built(hub_dir, record, built)
    count, which = f"{len(done)} of {total} steps", ", ".join(map(str, done))
    if built.unread and len(done) < total:
        return f"; built: unknown (at least {count}" + (f": {which})" if done else ")")
    return f"; built: {count}" + (f" ({which})" if done else "")


def idea_line(item):
    backlog_script = backlog_mod()
    state = item.get("outcome") or f"parked. Why: {backlog_script.prose(item, 'why') or '-'}. When: {backlog_script.prose(item, 'when') or '-'}"
    return f"- {item['id']} ({item.get('area') or 'feature-wide'}): {item.get('title', '')}. Status: {state}."


def open_item_lines(hub_dir, check):
    return [
        f"- {question_ref(check['name'], item['id'])} ({(item['fields'].get('Weight') or '?').split()[0]}): {item['text']}"
        for item in open_check_items(hub_dir, check["name"])
    ]


def brief_open_items(body):
    return re.findall(r"^\s*[-*] \[ \] (.*)$", section(body, "Open items"), re.M)


def retired_line(recs, record):
    if record.get("status") != "superseded":
        return f"{record['id']} {record.get('status')}"
    end = successor(recs, record["id"])
    if recs.get(end, {}).get("status") != "active":
        return f"{record['id']} superseded (chain ends at {end}, {recs.get(end, {}).get('status', 'missing')})"
    return f"{record['id']} superseded (now {end})"


def digest(hub_dir, worktree):
    record_list = records(hub_dir)
    recs = {record["id"]: record for record in record_list}
    out = []
    out += ["# Summary", "", feature_summary(hub_dir) or "(none)", ""]
    live = [record for record in record_list if record.get("status") == "active" and record.get("type") != "brainstorm"]
    lines, built = build_log(hub_dir)
    for record in sorted(live, key=lambda record: (record.get("area", ""), type_rank(record))):
        _, body = parse(record["path"])
        out += [
            f"===== {record['id']} {record['type']} (area: {record.get('area') or 'feature-wide'}; from: {record.get('from') or '-'}; supersedes: {record.get('supersedes') or '-'}{built_mark(hub_dir, record, built)})",
            body.strip(),
            "",
        ]
    out += ["# Brainstorms (history; one line each)", ""]
    out += [
        f"- {record['id']} ({record.get('area') or 'feature-wide'}): {record.get('title', '')}. {gist(record)}"
        for record in record_list
        if record.get("type") == "brainstorm"
    ] + [""]
    out += [
        "# Superseded or discarded (ids only, a superseded one with its successor)",
        "",
        ", ".join(retired_line(recs, record) for record in record_list if record.get("status") in ("superseded", "discarded")) or "none",
        "",
    ]
    check_list = checks(hub_dir)
    for kind, words in OPEN_ITEMS.items():
        out += [f"# Open {words}", ""] + [line for check in check_list if check["kind"] == kind for line in open_item_lines(hub_dir, check)] + [""]
    out += ["# Build progress", ""] + lines
    out += ["", "# Ideas", ""]
    out += [idea_line(idea) for idea in backlog_mod().feature_ideas(worktree, include_closed=True)] or ["none"]
    out += ["", "# Open items in active briefs", ""]
    for record in live:
        if record["type"] != "brief":
            continue
        _, body = parse(record["path"])
        out += [f"- {record['id']}: {item}" for item in brief_open_items(body)]
    return "\n".join(out) + "\n"


def stamp_overview(hub_dir, worktree):
    path = paths.overview(hub_dir)
    if not os.path.exists(path):
        sys.exit(f"{path} does not exist; write it first")
    stamped = ids.created()
    text = open(path, encoding="utf-8").read()
    text = re.sub(r"^Generated .* \(basis [0-9a-f]+\)\..*\n+", "", text, flags=re.M)
    lines = text.split("\n", 1)
    stamp = (
        f"Generated {stamped} (basis {basis_of(records(hub_dir))}). Do not edit:"
        ' regenerate it by saying "refresh the overview"; a change of substance is a new record.\n\n'
    )
    text = lines[0] + "\n\n" + stamp + (lines[1].lstrip("\n") if len(lines) > 1 else "")
    open(path, "w", encoding="utf-8").write(text)
    concatenate(hub_dir, worktree)
    return stamped


def items_mod():
    return load_script("items.py")


def backlog_mod():
    return load_script("backlog.py")


def area_for(worktree, text):
    record_list = records(hub(worktree))
    known = ids_of(record_list)
    ref = ids.only(text, known, *RECORD_KINDS)
    if names(worktree, [ref], known)[0].name is None:
        sys.exit(f"{text} is not a record, requirement, or design question in this feature")
    return record_for(record_list, ref).get("area", "")


def stored_sources(worktree, text, record_list, with_every_name=False):
    """(the parts of --from text as stored, the records they cite): one part per
    comma, each stored as stored_ids gives it."""
    parts = stored_ids(worktree, comma_list(text), with_every_name)
    cited = [entry_with_id(record_list, part) for part in parts]
    return parts, [record for record in cited if record]


def inherited_area(old, cited):
    """The area of a new record given none: the area of the record it supersedes,
    else the one area its cited records share, else feature-wide."""
    if old:
        return old.get("area", "")
    areas = {record.get("area", "") for record in cited}
    return areas.pop() if len(areas) == 1 else ""


def start_feature(worktree, name, summary=""):
    hub_dir = hub(worktree)
    repo_name = config.repo_of(hub_dir).name
    paths.ensure(hub_dir)
    os.makedirs(paths.records_dir(hub_dir), exist_ok=True)
    path = paths.feature_meta(hub_dir)
    if os.path.exists(path):
        sys.exit(f"{path} already exists")
    open(path, "w", encoding="utf-8").write(
        f"# Feature: {name}\n\nStarted {datetime.date.today().isoformat()} in {repo_name} ({hub_dir}). Edit freely.\n\n"
        f"## Summary\n\n{summary or 'One paragraph: what the feature is for and who it serves.'}\n"
    )
    concatenate(hub_dir, worktree)
    return path


def opening_fields(rtype, title, repo, sources, old):
    """The header a new record of any scope starts with, but for its id and created time."""
    return {
        "type": rtype,
        "title": title.rstrip("."),
        "date": datetime.date.today().isoformat(),
        "repo": repo,
        "status": "" if rtype == "brainstorm" else "active",
        "from": ", ".join(sources),
        "supersedes": old["id"] if old else "",
    }


def supersede(old, new_id):
    set_fields(old, status="superseded", superseded_by=new_id, note=None)


def refuse_if_retired(record, action, when_replaced="so use that one instead"):
    """Exit when record is superseded or discarded, so nothing is written for it."""
    if record.get("status") == "superseded" and record.get("superseded_by"):
        sys.exit(f"{record['id']} is superseded by {record['superseded_by']}; {action} needs an active record, {when_replaced}")
    if record.get("status") in PAST:
        sys.exit(f"{record['id']} is {record['status']}; {action} needs an active record, so reactivate it first")


def refuse_narrower_supersede(old, scope, rtype="guidance"):
    """Exit when a new record at scope would supersede old from a narrower scope.
    The wider store is shared beyond this scope, so the supersede would retire old
    there too while its replacement holds only here."""
    old_scope = SCOPE_OF_HOME[ids.parse(old["id"]).home]
    if SCOPES.index(scope) >= SCOPES.index(old_scope):
        return
    sys.exit(
        f"{old['id']} holds for the whole {old_scope.name}, and a {scope.name} {rtype} superseding it would retire it there"
        f" while the new one holds only for this {scope.name}. For an exception, record the new one without --supersedes,"
        f" so the narrower one holds beside {old['id']}. To move the rule to the {scope.name}, discard {old['id']}"
        f' with --note "rerouted: to {scope.name} {rtype}" and record the new one without --supersedes.'
    )


REACTIVATED = "reactivated"


def unfinished_supersede(rules, old, title):
    """The active rule of an earlier run that wrote a rule of this title for old
    and stopped before marking old superseded, else None."""
    return next(
        (
            rule
            for rule in rules
            if rule.get("supersedes") == old["id"]
            and rule.get("status") == "active"
            and rule.get("title") == title.rstrip(".")
            and not old.get("superseded_by")
            and old.get("note") != REACTIVATED
        ),
        None,
    )


def finish_unfinished_supersede(worktree, rules, old, title):
    """The header and path of the rule an earlier run left unfinished for old,
    after marking old superseded by it, else None."""
    unfinished = unfinished_supersede(rules, old, title)
    if not unfinished:
        return None
    supersede(old, unfinished["id"])
    concatenate(hub(worktree), worktree)
    return unfinished, unfinished["path"]


def new_record(worktree, rtype, title, src="", area=None, repo=None, supersedes=None):
    hub_dir = hub(worktree)
    old = find_with_rules(worktree, supersedes) if supersedes else None
    if old:
        refuse_if_retired(old, "superseding it")
        refuse_narrower_supersede(old, FEATURE_SCOPE, rtype)
        finished = finish_unfinished_supersede(worktree, records(hub_dir), old, title)
        if finished:
            return finished
    record_id = next_feature_id(hub_dir, ids.KIND_OF_TYPE[rtype])
    parts, cited = stored_sources(worktree, src, records(hub_dir))
    area = area if area is not None else inherited_area(old, cited)
    meta = {
        "id": record_id,
        "created": ids.created(),
        **opening_fields(rtype, title, repo or config.repo_of(worktree).name, parts, old),
        "area": slug(area) if area else "",
    }
    path = os.path.join(paths.records_dir(hub_dir), ids.record_file(ids.local(record_id), rtype, slug(title)))
    try:
        write_atomic(path, markdown_text.render(meta, f"\n# {meta['id']}. {meta['title']}\n\n", FIELDS), exclusive=True)
    except FileExistsError:
        sys.exit(f"{path} already exists, so {meta['id']} was not written; run the command again for a new number")
    if old:
        supersede(old, meta["id"])
    concatenate(hub_dir, worktree)
    return meta, path


def new_rule(worktree, home, title, src="", supersedes=None):
    """Write the header of a new branch or repository rule, and return it and the
    file's path. A repository rule outlives the worktree and the feature its
    sources name, so each source is stored with its name."""
    repo, branch = slots_of(worktree)
    files = rule_item_files(worktree, home, repo, branch)
    old = find_with_rules(worktree, supersedes) if supersedes else None
    if old:
        refuse_if_retired(old, "superseding it")
        refuse_narrower_supersede(old, SCOPE_OF_HOME[home])
        finished = finish_unfinished_supersede(worktree, read_rules(worktree, home).items, old, title)
        if finished:
            return finished
    sources, _ = stored_sources(worktree, src, [], with_every_name=home == ids.REPOSITORY)
    meta = {**opening_fields("guidance", title, repo, sources, old), "branch": branch}
    rule_id, refusal = stores.create(files, meta, "\n", FIELDS)
    if refusal:
        sys.exit(refusal)
    if old:
        supersede(old, rule_id)
    concatenate(hub(worktree), worktree)
    return meta, stores.item_path(files, rule_id)


def scope_of_new(args):
    """The scope a new record is written at; exits when the flags ask for one it cannot have."""
    if args.scope and args.type != "guidance":
        sys.exit(f"--scope is for guidance; a {args.type} is always a record of the feature")
    scope = SCOPE_OF_WORD[args.scope] if args.scope else FEATURE_SCOPE
    if scope != FEATURE_SCOPE and args.area is not None:
        sys.exit(f"--area is for a feature rule; a {scope.name} rule has no area")
    if scope != FEATURE_SCOPE and args.repo is not None:
        sys.exit(f"--repo is for a feature rule; a {scope.name} rule is written for this worktree's repository")
    return scope


TAKES_A_RULE = ("path", "discard", "reactivate")


def needs_no_feature(args):
    """Whether a command, as given, is about branch and repository rules, which are kept outside the feature."""
    if args.cmd == "new":
        return bool(args.scope) and args.scope != FEATURE_SCOPE.word
    if args.cmd == "list":
        return args.type == "guidance"
    if args.cmd in TAKES_A_RULE:
        return bool(ids.resolve(args.rid, ids_of(branch_and_repository_rules(args.wt)), ids.GUIDE))
    return False


def listed_records(args, hub_dir):
    """What list reads: the feature's records, or for guidance the rules of the three scopes, narrowest first."""
    if args.type != "guidance":
        return records(hub_dir)
    return warned_rules(args.wt)


WRITES_THEN_INDEXES = ("start", "new", "discard", "reactivate", "tag", "rename-area", "stamp-overview")


def print_hub(args):
    print(hub(args.wt))


def print_names(args):
    known = feature_ids(args.wt)
    print("\n".join(name_line(entry, known) for entry in names(args.wt, args.ids, known)))


def print_role(args):
    if args.set:
        set_role(args.wt, args.set)
    print(role(args.wt))


WITHOUT_FEATURE = {"hub": print_hub, "names": print_names, "role": print_role}


def main():
    parser = argparse.ArgumentParser()
    subparsers = parser.add_subparsers(dest="cmd", required=True)
    subparsers.add_parser("hub").add_argument("wt")
    start_parser = subparsers.add_parser("start")
    start_parser.add_argument("wt")
    start_parser.add_argument("name")
    start_parser.add_argument("--summary", default="")
    new_parser = subparsers.add_parser("new")
    new_parser.add_argument("wt")
    new_parser.add_argument("type", choices=TYPES)
    new_parser.add_argument("title")
    new_parser.add_argument("--repo")
    new_parser.add_argument("--from", dest="src")
    new_parser.add_argument("--supersedes")
    new_parser.add_argument("--area")
    new_parser.add_argument("--scope", choices=SCOPE_OF_WORD)
    list_parser = subparsers.add_parser("list")
    list_parser.add_argument("wt")
    list_parser.add_argument("--type", choices=TYPES)
    list_parser.add_argument("--active", action="store_true")
    list_parser.add_argument("--repo")
    list_parser.add_argument("--area")
    subparsers.add_parser("areas").add_argument("wt")
    tag_parser = subparsers.add_parser("tag")
    tag_parser.add_argument("wt")
    tag_parser.add_argument("rid")
    tag_parser.add_argument("--area")
    rename_area_parser = subparsers.add_parser("rename-area")
    rename_area_parser.add_argument("wt")
    rename_area_parser.add_argument("old")
    rename_area_parser.add_argument("new")
    path_parser = subparsers.add_parser("path")
    path_parser.add_argument("wt")
    path_parser.add_argument("rid")
    discard_parser = subparsers.add_parser("discard")
    discard_parser.add_argument("wt")
    discard_parser.add_argument("rid")
    discard_parser.add_argument("--note")
    reactivate_parser = subparsers.add_parser("reactivate")
    reactivate_parser.add_argument("wt")
    reactivate_parser.add_argument("rid")
    subparsers.add_parser("index").add_argument("wt")
    for command in ("digest", "stamp-overview", "overview-status", "suggest"):
        subparsers.add_parser(command).add_argument("wt")
    names_parser = subparsers.add_parser("names")
    names_parser.add_argument("wt")
    names_parser.add_argument("ids", nargs="+")
    role_parser = subparsers.add_parser("role")
    role_parser.add_argument("wt")
    role_parser.add_argument("--set", choices=ROLES)
    args = parser.parse_args()

    if args.cmd in WITHOUT_FEATURE:
        WITHOUT_FEATURE[args.cmd](args)
        return
    hub_dir = hub(args.wt)
    # concatenate exits on a worktree with no config row, so look it up before a record changes.
    if args.cmd in WRITES_THEN_INDEXES:
        config.repo_of(args.wt)
    if args.cmd == "start":
        print(start_feature(args.wt, args.name, args.summary))
        return
    if not started(hub_dir) and not needs_no_feature(args):
        sys.exit(f'no feature in {paths.feature_dir(hub_dir)}; start one with: records.py start {args.wt} "name"')

    if args.cmd == "new":
        scope = scope_of_new(args)
        if scope == FEATURE_SCOPE:
            meta, path = new_record(args.wt, args.type, args.title, args.src, args.area, args.repo, args.supersedes)
        else:
            meta, path = new_rule(args.wt, scope.home, args.title, args.src, args.supersedes)
        print(
            f"{meta['id']} {path}"
            + (f" (area {meta['area']})" if meta.get("area") else "")
            + (f" (supersedes {meta['supersedes']})" if meta["supersedes"] else "")
        )
    elif args.cmd == "list":
        for record in listed_records(args, hub_dir):
            if args.type and record.get("type") != args.type:
                continue
            if args.repo and record.get("repo") != args.repo:
                continue
            if args.area is not None and record.get("area", "") != ("" if args.area == "-" else args.area):
                continue
            if args.active and (record.get("type") == "brainstorm" or record.get("status") != "active"):
                continue
            extra = "; ".join(f"{field}: {record[field]}" for field in ("from", "supersedes", "superseded_by", "note") if record.get(field))
            print(
                f"{record['id']} {record.get('type', '')}: {record.get('title', '')}  [{record.get('repo', '')}{' ' + record['area'] if record.get('area') else ''} {record.get('date', '')} {record.get('status', '') or 'record'}{'; ' + extra if extra else ''}]  {os.path.relpath(record['path'], hub_dir)}"
            )
    elif args.cmd == "path":
        print(find_with_rules(args.wt, args.rid)["path"])
    elif args.cmd == "discard":
        record = find_with_rules(args.wt, args.rid)
        if record.get("type") == "brainstorm":
            sys.exit("brainstorms have no status; they stay as history")
        refuse_if_retired(record, "discarding it", "and it is already retired, so there is nothing to discard")
        set_fields(record, status="discarded", note=args.note)
        concatenate(hub_dir, args.wt)
        print(f"{record['id']} discarded")
    elif args.cmd == "reactivate":
        record = find_with_rules(args.wt, args.rid)
        if record.get("status") not in PAST:
            sys.exit(f"{record['id']} is {record.get('status') or 'a brainstorm, which has no status'}; only a superseded or discarded record is reactivated")
        set_fields(record, status="active", superseded_by=None, note=REACTIVATED if record.get("superseded_by") else None)
        concatenate(hub_dir, args.wt)
        print(f"{record['id']} active")
    elif args.cmd == "areas":
        area_stats = {}
        for record in records(hub_dir):
            area = record.get("area") or "(feature-wide)"
            stats = area_stats.setdefault(area, {"n": 0, "active": 0, "last": ""})
            stats["n"] += 1
            stats["active"] += record.get("status") == "active"
            stats["last"] = max(stats["last"], record.get("date", ""))
        for area, stats in area_stats.items():
            print(f"{area}\t{plural(stats['n'], 'record')}, {stats['active']} active, last {stats['last']}")
    elif args.cmd == "tag":
        record = find(hub_dir, args.rid)
        set_fields(record, area=slug(args.area) if args.area else None)
        concatenate(hub_dir, args.wt)
        print(f"{record['id']} " + (f"area {slug(args.area)}" if args.area else "feature-wide"))
    elif args.cmd == "rename-area":
        hit = [record for record in records(hub_dir) if record.get("area") == args.old]
        if not hit:
            sys.exit(f"no record has area {args.old}")
        for record in hit:
            set_fields(record, area=slug(args.new))
        concatenate(hub_dir, args.wt)
        print(f"{len(hit)} records moved from {args.old} to {slug(args.new)}")
    elif args.cmd == "index":
        for problem in record_file_problems(hub_dir):
            print(f"warning: {problem}", file=sys.stderr)
        for record in records(hub_dir):
            problem = record.get("type") == "plan" and misplaced_steps(record)
            if problem:
                print(f"warning: {problem}", file=sys.stderr)
        concatenate(hub_dir, args.wt)
        print(paths.feature_md(hub_dir))
    elif args.cmd == "digest":
        sys.stdout.write(digest(hub_dir, args.wt))
    elif args.cmd == "stamp-overview":
        print(f"overview stamped {stamp_overview(hub_dir, args.wt)}")
    elif args.cmd == "overview-status":
        print(re.sub(r"\[overview.md\]\(overview.md\)", paths.overview(hub_dir), overview_line(hub_dir)))
    elif args.cmd == "suggest":
        print("\n".join(suggestions(hub_dir) + (["The overview is missing or stale; refresh it."] if overview_stale(hub_dir) else [])) or "nothing to suggest")


if __name__ == "__main__":
    main()
