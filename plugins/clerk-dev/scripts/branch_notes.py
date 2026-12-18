"""The branch notes in the worktree's .clerk-dev directory: their title, their sections, and the Role and Base lines above the first section."""

import os, re, sys
from typing import NamedTuple
from atomic_files import read_text, write_atomic
from markdown_text import headings, plural
import gitutil, paths


class StatedLine(NamedTuple):
    lines: tuple
    value: str


class BranchNotes(NamedTuple):
    preamble: str
    sections: dict


class BaseRef(NamedTuple):
    ref: str
    stacked_on: str
    named: str
    why_lapsed: str

    @property
    def lapsed(self):
        return f"{self.named} {self.why_lapsed}" if self.why_lapsed else ""


NOTES_TITLE = "# Branch notes\n"
FIRST_SECTION = re.compile(r"^## ", re.M)
ROLE = "Role"
AUTHOR, REVIEWER, UNSET = "author", "reviewer", "unset"
ROLES = (AUTHOR, REVIEWER)
BASE = "Base"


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


def key_line(key, rest):
    return re.compile(r"^[ \t]*(?:[-*][ \t]+)?\**" + re.escape(key) + r"\**:\**" + rest, re.M | re.I)


def stated_line(notes, key, fold=lambda value: value):
    """The `key:` lines above the notes' first section, as written; None when there are no notes or no such line. Its value is the first line's, folded, or None when the folded values differ."""
    found = list(key_line(key, r"(.*)$").finditer(notes.preamble)) if notes else []
    if not found:
        return None
    values = {fold(match.group(1).strip()) for match in found}
    value = values.pop() if len(values) == 1 else None
    return StatedLine(tuple(match.group(0).strip() for match in found), value)


def stated_role(notes):
    return stated_line(notes, ROLE, str.lower)


def stated_base(notes):
    return stated_line(notes, BASE)


def disagreement(key, stated):
    return f"the branch notes' {key} lines disagree: {' and '.join(f'`{line}`' for line in stated.lines)}"


def role_problem(stated):
    if stated.value is None:
        return disagreement(ROLE, stated)
    return f"the branch notes' line `{stated.lines[0]}` names neither {AUTHOR} nor {REVIEWER}"


def role(worktree):
    """The branch's role: AUTHOR or REVIEWER as its Role lines say, UNSET without one; exits naming the lines when they say anything else or disagree."""
    stated = stated_role(read_branch_notes(worktree))
    if stated is None:
        return UNSET
    if stated.value not in ROLES:
        sys.exit(role_problem(stated))
    return stated.value


def with_line(text, key, value, under=None):
    """The notes text with exactly one `key:` line, saying value: the first one above the first section replaced and any others dropped, else inserted under the `under:` line when there is one, else under the title."""
    line = f"{key}: {value}"
    preamble = preamble_of(text)
    first = key_line(key, r"(.*)$").search(preamble)
    if first:
        return preamble[: first.start()] + line + key_line(key, r".*\n?").sub("", preamble[first.end() :]) + text[len(preamble) :]
    anchor = under and key_line(under, r".*$").search(preamble)
    if anchor:
        return f"{text[: anchor.end()]}\n{line}{text[anchor.end() :]}"
    title = re.match(r"# .*(?:\n|\Z)", preamble)
    head, tail = (f"{title.group(0).rstrip()}\n\n", text[title.end() :]) if title else ("", text)
    return f"{head}{line}\n" + ("\n" if tail and not tail.startswith("\n") else "") + tail


def without_line(text, key):
    preamble = preamble_of(text)
    return key_line(key, r".*\n?").sub("", preamble) + text[len(preamble) :]


def with_role(text, value):
    return with_line(text, ROLE, value)


def with_base(text, branch):
    return with_line(text, BASE, branch, under=ROLE)


def edit_notes(worktree, edit):
    """Writes edit's result over the notes, starting from the title when there are none; writes nothing when edit changes nothing."""
    path = paths.notes(worktree)
    text = read_text(path, NOTES_TITLE, strip=False)
    edited = edit(text)
    if edited == text:
        return
    if not os.path.exists(path):
        paths.ensure(worktree)
    write_atomic(path, edited)


def set_role(worktree, value):
    edit_notes(worktree, lambda text: with_role(text, value))


def set_base(worktree, branch):
    edit_notes(worktree, lambda text: with_base(text, branch))


def clear_base(worktree):
    edit_notes(worktree, lambda text: without_line(text, BASE))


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


def base(worktree):
    """The ref the branch is measured against: the Base line's branch while it holds, else the remote main; with the branch it is stacked on, or why the Base line no longer holds. Exits naming the Base lines when they disagree."""
    stated = stated_base(read_branch_notes(worktree))
    main = gitutil.remote_main(worktree)
    if stated is None:
        return BaseRef(main, "", "", "")
    if stated.value is None:
        sys.exit(disagreement(BASE, stated))
    branch = stated.value
    if not branch:
        sys.exit(f"the branch notes' line `{stated.lines[0]}` names no branch")
    ref = gitutil.branch_ref(worktree, branch)
    if not ref:
        return BaseRef(main, "", branch, "no longer exists here or on origin")
    if main and gitutil.is_ancestor(worktree, ref, main):
        return BaseRef(main, "", branch, f"is contained in {main}")
    return BaseRef(ref, branch, branch, "")


def stacked_on_text(found):
    """The branch the worktree is stacked on, or none, with why when its Base line no longer holds."""
    if found.stacked_on or not found.why_lapsed:
        return found.stacked_on or "none"
    return f"none (the Base line names {found.named}, which {found.why_lapsed})"


def merge_base_with(worktree, ref):
    args = ("merge-base", "HEAD", ref)
    result = gitutil.git_run(worktree, *args)
    if result.returncode > 1:
        if not gitutil.git(worktree, "rev-parse", "--verify", "-q", "HEAD"):
            return ""
        sys.exit(gitutil.git_failure(worktree, args, result))
    return result.stdout.strip()


def branch_base(worktree):
    """The merge base with the base ref, or "" when there is none."""
    found = base(worktree)
    if not found.ref:
        gitutil.git(worktree, "rev-parse", "--git-dir", check=True)
        return ""
    start = merge_base_with(worktree, found.ref)
    main = gitutil.remote_main(worktree)
    if not (found.stacked_on and start and main):
        return start
    # A base branch squash-merged into main is never contained in it, so once the branch is rebased onto main, main's merge base is the nearer one.
    on_main = merge_base_with(worktree, main)
    return on_main if on_main and gitutil.is_ancestor(worktree, start, on_main) else start
