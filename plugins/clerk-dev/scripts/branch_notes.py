"""The branch notes in the worktree's .clerk-dev directory: their title, their sections, and the Role line above the first section."""

import os, re, sys
from typing import NamedTuple
from atomic_files import read_text, write_atomic
from markdown_text import headings, plural
import paths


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
    text = read_text(path)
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
    write_atomic(path, with_role(read_text(path, NOTES_TITLE, strip=False), value))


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
