import re
from typing import NamedTuple

RECORD, REF, CHECK, SURVEY = "record", "ref", "check", "survey"
PASS, BUILD, MILESTONE, DEFERRED, QUESTION, BACKLOG = "pass", "build", "milestone", "deferred", "question", "backlog"

RECORD_LEADS = {"brainstorm": "STORM-", "design": "DESIGN-", "decision": "DEC-", "guidance": "GUIDE-",
                "pieces": "PIECES-", "plan": "PLAN-", "brief": "BRIEF-"}
ITEM_LEADS = {PASS: "PASS-", BUILD: "BUILD-", MILESTONE: "MILE-", DEFERRED: "DEFER-", QUESTION: "Q-", BACKLOG: "BL-"}
ALIASES = {"IDEAS-": RECORD, "R": RECORD, "P": PASS, "B": BUILD, "M": MILESTONE, "D": DEFERRED, "Q": QUESTION}
QUALIFIED = (BACKLOG,)
REPO_NAME = r"[A-Za-z0-9_.-]+"
TYPE_ALIASES = {"spec": "brief", "capabilities": "pieces"}
SURVEY_LEAD = "SURVEY-"

RECORD_TYPES = tuple(RECORD_LEADS)
ITEMS = tuple(ITEM_LEADS)
RECORD_KINDS = (CHECK, REF, RECORD)
ORDER = RECORD_KINDS + (SURVEY,) + ITEMS

class Id(NamedTuple):
    kind: str
    n: int
    sub: int | None = None
    q: int | None = None
    record: str | None = None
    repo: str | None = None

def record_type(name): return TYPE_ALIASES.get(name, name)

def record(number, rtype):
    if rtype not in RECORD_LEADS: raise ValueError(f"{rtype!r} is not a record type")
    return f"{RECORD_LEADS[rtype]}{number}"

def item(kind, number): return f"{ITEM_LEADS[kind]}{number}"
def qualified(repo, iid): return f"{repo}:{iid}" if repo else iid
def ref(record_id, number): return f"{record_id}.{number}"
def check(record_id, number): return f"{record_id}-{number}"
def in_check(check_name, question_id): return f"{check_name}.{question_id}"
def survey(number): return f"{SURVEY_LEAD}{number}"

def record_file(number, rtype, slug): return f"{number:03d}-{rtype}-{slug}.md"
def check_file(check_name): return f"{check_name}.md"
def check_from_file(filename): return filename[:-3] if filename.endswith(".md") else None

def _written(kind):
    if kind == RECORD: return list(RECORD_LEADS.values())
    if kind == SURVEY: return [SURVEY_LEAD]
    return [ITEM_LEADS[kind]]

def _leads(kind): return _written(kind) + [lead for lead, lead_kind in ALIASES.items() if lead_kind == kind]

def _alternatives(leads):
    return "(?:" + "|".join(re.escape(lead) for lead in sorted(leads, key=len, reverse=True)) + ")"

def _shape(kind, named):
    def group(name, body): return f"(?P<{name}>{body})" if named else body
    number = group("n", r"\d+")
    question = r"(?:\." + _alternatives(_leads(QUESTION)) + group("q", r"\d+") + ")?"
    if kind == SURVEY: return _alternatives(_leads(kind)) + number + question
    if kind in ITEM_LEADS: return (f"(?:{group('repo', REPO_NAME)}:)?" if kind in QUALIFIED else "") + _alternatives(_leads(kind)) + number
    rec = group("record", _alternatives(_leads(RECORD)) + number)
    if kind == RECORD: return rec
    if kind == REF: return rec + r"\." + group("sub", r"\d+")
    return rec + "-" + group("sub", r"\d+") + question

def pattern(*kinds): return "(?:" + "|".join(_shape(kind, False) for kind in ORDER if kind in kinds) + ")"

PARSERS = [(kind, re.compile(_shape(kind, True))) for kind in ORDER]
def _dashless():
    stems = [lead[:-1] for lead in (*RECORD_LEADS.values(), *ITEM_LEADS.values(), SURVEY_LEAD, *ALIASES) if lead.endswith("-")]
    return re.compile("^(" + "|".join(sorted(stems, key=len, reverse=True)) + r")(?=\d)")

DASHLESS = _dashless()
BARE = re.compile(r"(\d+)(?:\.(\d+))?")
QUALIFIER = re.compile(rf"({REPO_NAME}:)?(.*)", re.S)

def _int(text): return int(text) if text is not None else None

def parse(text):
    if not text: return None
    for kind, regex in PARSERS:
        match = regex.fullmatch(text)
        if match:
            got = match.groupdict()
            return Id(kind, int(got["n"]), _int(got.get("sub")), _int(got.get("q")), got.get("record"), got.get("repo"))
    return None

def _parsed(text):
    parsed = parse(text)
    if parsed is None: raise ValueError(f"{text!r} is not an id")
    return parsed

def kind_of(text):
    parsed = parse(text)
    return parsed.kind if parsed else None

def number(text): return _parsed(text).n

def key(text):
    parsed = parse(text)
    return (*parsed[:4], parsed.repo) if parsed else None

def same(left, right):
    left_key = key(left)
    return left_key is not None and left_key == key(right)

def sort_key(text):
    parsed = _parsed(text)
    return (parsed.n,) if parsed.sub is None else (parsed.n, parsed.sub)

def next_number(texts, kind):
    return max([parsed.n for parsed in map(parse, texts) if parsed and parsed.kind == kind] or [0]) + 1

def normalize(text):
    repo, rest = QUALIFIER.fullmatch(text.strip()).groups()
    return (repo or "") + DASHLESS.sub(r"\1-", rest.upper(), count=1)

def read(text, *kinds):
    normalized = normalize(text)
    parsed = parse(normalized)
    if parsed: return parsed if parsed.kind in kinds else None
    match = BARE.fullmatch(normalized)
    if not match: return None
    kind = REF if match.group(2) else next((candidate for candidate in kinds if candidate != REF), None)
    return Id(kind, int(match.group(1)), _int(match.group(2))) if kind in kinds else None

def _with_question(name, question): return name if question is None else in_check(name, item(QUESTION, question))

def render(parsed, rtype=None):
    if parsed.kind == SURVEY: return _with_question(survey(parsed.n), parsed.q)
    if parsed.kind in ITEM_LEADS: return qualified(parsed.repo, item(parsed.kind, parsed.n))
    rec = record(parsed.n, rtype)
    if parsed.kind == RECORD: return rec
    if parsed.kind == REF: return ref(rec, parsed.sub)
    return _with_question(check(rec, parsed.sub), parsed.q)

def complete(text, kind, *also):
    parsed = read(text, kind, *also)
    return render(parsed) if parsed and parsed.kind in ITEM_LEADS else normalize(text)

def canonical(text, types):
    parsed = parse(text)
    if parsed is None or (parsed.kind in RECORD_KINDS and parsed.n not in types): return text
    return render(parsed, types.get(parsed.n))

def rewrite(text, types):
    return re.sub(rf"\b{pattern(*ORDER)}\b", lambda match: canonical(match.group(0), types), text)

def mentions(text, *kinds): return re.findall(rf"\b{pattern(*kinds)}\b", text)

def records_in(text, refs=True):
    return re.findall(rf"\b{pattern(RECORD)}\b" + ("" if refs else r"(?!\.\d)"), text)
