#!/usr/bin/env python3
import argparse, re, secrets, sys
from datetime import datetime, timezone
from typing import NamedTuple

KINDS = (STORM, DESIGN, DEC, GUIDE, PIECES, PLAN, BRIEF, PASS, BUILD, MILE, DEFER, BL, F, SURVEY, CHECK, Q) = (
    "STORM", "DESIGN", "DEC", "GUIDE", "PIECES", "PLAN", "BRIEF", "PASS", "BUILD", "MILE", "DEFER", "BL", "F", "SURVEY", "CHECK", "Q")
KIND_OF_TYPE = {"brainstorm": STORM, "design": DESIGN, "decision": DEC, "guidance": GUIDE, "pieces": PIECES, "plan": PLAN, "brief": BRIEF}
RECORD_TYPES = tuple(KIND_OF_TYPE)

REPOSITORY, FEATURE, WORKTREE = "repository", "feature", "worktree"
HOMES = {(True, False): REPOSITORY, (False, True): FEATURE, (True, True): WORKTREE}

ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"
NUMBER_LENGTH = 7
SHORTEST = 4

# Ends in "-": a class that adds characters to these puts them first, or the "-" makes a range.
REPO_CHARS = "A-Za-z0-9_.-"
REPO_NAME = f"[{REPO_CHARS}]+"
BRANCH = r"[^\s:]*"
KIND = "[A-Z]+"
NUMBER = f"[{ALPHABET}]{{{NUMBER_LENGTH}}}"
PARTS = rf"(?:\.(?:{KIND}-)?[0-9]+)*"

DETACHED = "HEAD is detached, so a {kind} id has no branch to be written under; check out a branch, then run this again"

class Part(NamedTuple):
    kind: str
    number: str

class Id(NamedTuple):
    repo: str
    branch: str
    kind: str
    number: str
    parts: tuple[Part, ...] = ()

    @property
    def home(self): return HOMES.get((bool(self.repo), bool(self.branch)))

def _shape(kinds=(), named=False):
    def group(name, body): return f"(?P<{name}>{body})" if named else f"(?:{body})"
    kind = "|".join(map(re.escape, kinds)) or KIND
    return f"{group('repo', f'(?:{REPO_NAME})?')}:{group('branch', BRANCH)}:{group('kind', kind)}-{group('number', NUMBER)}{group('parts', PARTS)}"

PARSER = re.compile(_shape(named=True))
TYPED_PART = r"\.(?:([A-Za-z]+)-?)?([0-9]+)"
TYPED = re.compile(rf"(?:(?P<repo>(?:{REPO_NAME})?):(?P<branch>{BRANCH}):)?(?P<lead>[0-9A-Za-z]+)(?:-(?P<prefix>[0-9A-Za-z]+))?(?P<parts>(?:{TYPED_PART})*)")
PREFIX = re.compile(f"[{ALPHABET}]{{1,{NUMBER_LENGTH}}}")
CHECK_FILE = re.compile(rf"(?P<local>{KIND}-{NUMBER}{PARTS}\.{CHECK}-[0-9]+)\.md")

def _parts(text): return tuple(Part(kind.upper(), number) for kind, number in re.findall(TYPED_PART, text))

def parse(text):
    match = PARSER.fullmatch(text or "")
    return Id(match["repo"], match["branch"], match["kind"], match["number"], _parts(match["parts"])) if match else None

def _parsed(text):
    parsed = parse(text)
    if parsed is None: raise ValueError(f"{text!r} is not a canonical id")
    return parsed

def _part_text(part): return f".{part.kind}-{part.number}" if part.kind else f".{part.number}"

def _local(kind, number, parts): return f"{kind}-{number}" + "".join(map(_part_text, parts))

def render(parsed): return f"{parsed.repo}:{parsed.branch}:{_local(parsed.kind, parsed.number, parsed.parts)}"

def _built(built):
    text = render(built)
    if parse(text) != built: raise ValueError(f"{text!r} is not a canonical id")
    return text

def _named(repo):
    if not repo: raise ValueError("this id needs a repository name; take it from the clerk-dev config")
    return repo

def _checked_out(branch, kind):
    if not branch: sys.exit(DETACHED.format(kind=kind))
    return branch

def repository_id(repo, kind, number): return _built(Id(_named(repo), "", kind, number))

def feature_id(branch, kind, number): return _built(Id("", _checked_out(branch, kind), kind, number))

def worktree_id(repo, branch, kind, number): return _built(Id(_named(repo), _checked_out(branch, kind), kind, number))

def part(canonical, number, kind=""):
    parsed = _parsed(canonical)
    return _built(parsed._replace(parts=(*parsed.parts, Part(kind, str(number)))))

def local(canonical):
    parsed = _parsed(canonical)
    return _local(parsed.kind, parsed.number, parsed.parts)

def record_file(local_name, rtype, slug): return f"{local_name}-{rtype}-{slug}.md"

def check_file(local_name): return f"{local_name}.md"

def check_from_file(filename):
    match = CHECK_FILE.fullmatch(filename)
    return match["local"] if match else None

def new_number(): return "".join(secrets.choice(ALPHABET) for _ in range(NUMBER_LENGTH))

def created(at=None):
    if at is not None and at.utcoffset() is None: raise ValueError(f"{at} has no time zone, so its UTC time is unknown")
    return (at or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")

def pattern(*kinds): return rf"(?:(?<![:{REPO_CHARS}]){_shape(kinds)}(?!\w))"

def mentions(text, *kinds): return re.findall(pattern(*kinds), text)

def _top_level(canonical):
    parsed = _parsed(canonical)
    if parsed.parts: raise ValueError(f"{canonical!r} is not a top-level id")
    return parsed

def _known(known): return {_top_level(canonical) for canonical in known}

def short(canonical, known):
    parsed = _parsed(canonical)
    top = parsed._replace(parts=())
    same_kind = {other for other in _known(known) if other.kind == top.kind}
    others = same_kind - {top}
    if top not in same_kind or any(other.number == top.number for other in others): return canonical
    shown = next(top.number[:length] for length in range(SHORTEST, NUMBER_LENGTH + 1)
                 if not any(other.number.startswith(top.number[:length]) for other in others))
    return _local(top.kind, shown, parsed.parts)

def _readings(typed, kinds):
    read = {(kind.upper(), prefix.lower()) for kind, prefix in typed if kind.isalpha()}
    return {(kind, prefix) for kind, prefix in read if PREFIX.fullmatch(prefix) and (not kinds or kind in kinds)}

def _with_kind(lead, prefix): return [(lead[:i], lead[i:]) for i in range(1, len(lead))] if prefix is None else [(lead, prefix)]

def _bare(lead, prefix, kinds): return [(kind, lead) for kind in kinds] if prefix is None else []

def resolve(text, known, *kinds):
    held = _known(known)
    typed = TYPED.fullmatch(text or "")
    if not typed: return []
    home = (typed["repo"], typed["branch"])
    slotted = typed["repo"] is not None
    if slotted: held = {other for other in held if (other.repo, other.branch) == home}
    with_kind = _readings(_with_kind(typed["lead"], typed["prefix"]), kinds)
    readings = with_kind | _readings(_bare(typed["lead"], typed["prefix"], kinds), kinds)
    matches = {Id(*home, kind, prefix) for kind, prefix in with_kind if slotted and len(prefix) == NUMBER_LENGTH}
    matches |= {other for other in held if any(other.kind == kind and other.number.startswith(prefix) for kind, prefix in readings)}
    parts = _parts(typed["parts"])
    return sorted(render(match._replace(parts=parts)) for match in matches)

def only(text, known, *kinds):
    found = resolve(text, known, *kinds)
    if not found: sys.exit(f"{text} names no id of this feature; type an id outside it whole, with its repository and branch")
    if len(found) > 1: sys.exit(f"{text} names more than one id; give one of them: {' or '.join(found)}")
    return found[0]

def new(kind):
    if not re.fullmatch(KIND, kind): sys.exit(f"{kind!r} is not a kind; give one in capital letters, as in SURVEY")
    return [f"{kind}-{new_number()}", f"created: {created()}"]

def main():
    parser = argparse.ArgumentParser(description="Plugin ids, in the form <repo>:<branch>:<KIND-number>.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("new", help="a new number for KIND and its created time, for a writer that cannot call new_number").add_argument("kind", metavar="KIND")
    args = parser.parse_args()
    for line in new(args.kind): print(line)

if __name__ == "__main__": main()
