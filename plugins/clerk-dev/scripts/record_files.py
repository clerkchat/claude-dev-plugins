"""The record store: reading and writing a feature's record, rule, check, and ledger files, and finding their entries."""

import datetime, json, os, re, sys
from typing import NamedTuple
from atomic_files import read_text, write_atomic
import config, gitutil, ids, markdown_text, paths, stores
from ids import CREATED_FORM, order
from markdown_text import body_section, parse, table_rows

TYPES = ids.RECORD_TYPES
RECORD_KINDS = tuple(ids.KIND_OF_TYPE.values())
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


REPO_COLUMN, WORKTREE_COLUMN, MAIN_COLUMN = "Repo", "Worktree", "Main"


def workspace(worktree):
    """(hub worktree or None, {repo: worktree}) from the workspace manifest."""
    text = read_text(paths.workspace(worktree), missing="")
    repos = {row[REPO_COLUMN]: row.get(WORKTREE_COLUMN, "") for row in table_rows(text) if row.get(REPO_COLUMN)}
    match = re.search(r"^Hub:\s*(\S+)", text, re.M)
    hub = None
    if match:
        hub = repos.get(match.group(1), match.group(1))
    return hub, repos


def workspace_text(job, setup, hub_dir, rows):
    """A workspace manifest naming hub_dir as its hub, with one (repo, worktree, main) row per repository; setup says how it was set up."""
    table = "\n".join(markdown_text.table((REPO_COLUMN, WORKTREE_COLUMN, MAIN_COLUMN), rows))
    return f"# Review workspace: {job}\n\nSet up {datetime.date.today().isoformat()} {setup}. Edit freely.\n\nHub: {hub_dir}\n\n{table}\n"


def workspace_rows(worktree):
    return {name: os.path.realpath(os.path.expanduser(path)) for name, path in workspace(worktree)[1].items()}


def row_named(rows, worktree):
    real = os.path.realpath(worktree)
    return next((name for name, path in rows.items() if path == real), None)


PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


def plugin_version():
    try:
        with open(os.path.join(PLUGIN_ROOT, ".claude-plugin", "plugin.json"), encoding="utf-8") as f:
            return json.load(f)["version"]
    except Exception:
        return None


def signature(version):
    return "Matthias' clerk-dev" + (f" {version}" if version else "")


def assisted_by(work, version):
    return f"<sub>{work} assisted by {signature(version)}</sub>"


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


QUESTION = rf"{ids.Q}-\d+"


def question_id(number):
    return f"{ids.Q}-{number}"


def question_number(text):
    """The number of a question typed as Q-3, q3, or 3, or None for any other text."""
    match = re.fullmatch(rf"(?:{ids.Q}-?)?(\d+)", text, re.I)
    return int(match.group(1)) if match else None


def question_ref(check_id, question):
    return ids.part(check_id, question_number(question), ids.Q)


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


def check_path(hub_dir, check_id):
    return os.path.join(paths.checks_dir(hub_dir), ids.check_file(ids.local(check_id)))


REVIEW_SKILL = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "skills", "review")
TRACKING = os.path.join(REVIEW_SKILL, "tracking.md")
ROUTING = os.path.join(REVIEW_SKILL, "routing.md")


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
