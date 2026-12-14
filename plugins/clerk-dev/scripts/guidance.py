"""The user's rules and the guidance file written from them.

A rule is a guidance record at one of three scopes (records.SCOPES). A feature
rule is a record of the hub. A branch rule and a repository rule are files of a
store of their own, named by their local id (GUIDE-k3f9xa2.md): the branch's in
the worktree's ledger, the repository's in its git common directory, which every
worktree of the repository shares.

The guidance file: Branch scope, the branch's Purpose and rules, the feature's active guidance, and the repository's Known noise."""

import functools, os, re, sys
from typing import Callable, NamedTuple
import config, gitutil, ids, paths, stores
from markdown_text import body_section
from records import (
    FIELDS,
    SCOPE_OF_HOME,
    TRACKING,
    branch_notes,
    concatenate,
    find_with_rules,
    gist,
    hub,
    opening_fields,
    parse,
    records,
    slots_of,
    started,
    stored_sources,
    supersede,
)


def branch_rule_id(worktree, number):
    return ids.worktree_id(*slots_of(worktree), ids.GUIDE, number)


def repository_rule_id(worktree, number):
    return ids.repository_id(config.repo_of(worktree).name, ids.GUIDE, number)


class RuleFiles(NamedTuple):
    dir_of: Callable[[str], str]
    id_of: Callable[[str, str], str]


RULE_FILES = {
    ids.WORKTREE: RuleFiles(paths.guidance_dir, branch_rule_id),
    ids.REPOSITORY: RuleFiles(paths.repo_guidance_dir, repository_rule_id),
}


def file_store(worktree, home):
    """The store of this worktree's branch rules or of its repository's. Reading
    it needs no config row and no git repository; the id of a new rule exits
    without the row, and a branch rule's without a branch."""
    files = RULE_FILES[home]
    return stores.Store(ids.GUIDE, files.dir_of(worktree), functools.partial(files.id_of, worktree), f"the {SCOPE_OF_HOME[home].name} rules", home)


def feature_rules(hub_dir):
    return [record for record in records(hub_dir) if record.get("type") == "guidance"]


def read(worktree, home):
    """A scope's rules of every status in the order they were made, and one line
    for each other file of its store saying what is wrong with it."""
    if home == ids.FEATURE:
        return stores.Read(feature_rules(hub(worktree)), [])
    return stores.read(file_store(worktree, home))


def read_scopes(worktree, homes=tuple(SCOPE_OF_HOME)):
    """The rules of several scopes as one read, in the order of homes: every scope, narrowest first, when none are given."""
    reads = [read(worktree, home) for home in homes]
    return stores.Read([rule for scope in reads for rule in scope.items], [problem for scope in reads for problem in scope.problems])


def branch_and_repository_rules(worktree):
    """The rules of every status that this worktree keeps outside the feature."""
    return read_scopes(worktree, tuple(RULE_FILES)).items


def new_rule(worktree, home, title, src="", supersedes=None):
    """Write the header of a new branch or repository rule, and return it and the
    file's path. A repository rule outlives the worktree and the feature its
    sources name, so each source is stored with its name."""
    store = file_store(worktree, home)
    repo = config.repo_of(worktree).name
    old = find_with_rules(worktree, supersedes) if supersedes else None
    sources, _ = stored_sources(worktree, src, [], with_every_name=home == ids.REPOSITORY)
    meta = {**opening_fields("guidance", title, repo, sources, old), "branch": gitutil.branch_of(worktree)}
    try:
        stores.create(store, meta, "\n", FIELDS)
    except FileExistsError as e:
        sys.exit(f"{e.filename} already exists, so {meta['id']} was not written; run the command again for a new number")
    if old:
        supersede(old, meta["id"])
    concatenate(hub(worktree), worktree)
    return meta, stores.item_path(store, meta["id"])


def active(rule_list, area=None):
    """The active rules of rule_list as (record, rule) pairs, feature-wide first,
    filtered to an area plus the feature-wide ones when one is given."""
    record_list = [record for record in rule_list if record.get("status") == "active"]
    if area is not None:
        record_list = [record for record in record_list if not record.get("area") or record.get("area") == area]
    return [(record, gist(record, limit=400)) for record in sorted(record_list, key=lambda record: record.get("area", ""))]


def rules(hub_dir, area=None):
    return active(feature_rules(hub_dir), area)


def labeled(label, text):
    """A bold label and its text: inline for one paragraph, below it for lists
    or several paragraphs."""
    if not text:
        return []
    if "\n\n" in text or re.match(r"^\s*(?:[-*+]|\d+\.)\s", text):
        return [f"**{label}:**", "", text, ""]
    return [f"**{label}:** " + re.sub(r"\s*\n\s*", " ", text), ""]


def rule_lines(heading, body, rule):
    return (
        [f"### {heading}", "", body_section(body, "Rule") or rule, ""]
        + labeled("Why", body_section(body, "Why"))
        + labeled("Applies to", body_section(body, "Applies to"))
    )


BRANCH_NAME_RE = re.compile(r"\b(?:feat|fix|chore|refactor|docs|test|hotfix|release)/[\w.-]+")


def code_named(text):
    for tok in re.findall(r"`([^`]+)`", text):
        if re.search(r"[/.(_]|[a-z][A-Z]", tok):
            return tok
    match = BRANCH_NAME_RE.search(text)
    return match.group(0) if match else None


def lint(label, text):
    tok = code_named(text)
    if not tok:
        return []
    start = re.sub(r"\s+", " ", text).strip()
    start = start if len(start) <= 60 else start[:60].rsplit(" ", 1)[0] + "..."
    return [f'warning: {label}: "{start}" names {tok}; guidance is for principles, consider a decision, requirement, or Purpose']


def noise(context):
    if not context or not os.path.exists(context):
        return ""
    return body_section(open(context, encoding="utf-8").read(), "Known noise")


def branch_scope_rule():
    return body_section(open(TRACKING, encoding="utf-8").read(), "Branch scope")


def guidance(worktree, area=None, context=None):
    purpose, branch_rules = branch_notes(worktree)
    out = [
        "# Guidance",
        "",
        "These are the user's standing rules for this worktree, narrowest scope first: the branch, then the feature. A rule that cannot hold is raised, not silently broken.",
        "",
        "## Branch scope",
        "",
        branch_scope_rule(),
        "",
        "### Purpose",
        "",
        purpose or ("No branch notes in this worktree." if purpose is None else "The branch notes have no Purpose."),
        "",
        "## Branch guidance",
        "",
    ]
    warnings = []
    for rule, body in branch_rules:
        out += [f"### {rule}", "", body, ""]
        warnings += lint("branch", rule)
    if not branch_rules:
        out += ["None.", ""]
    hub_dir = hub(worktree)
    if started(hub_dir):
        out += ["## Feature guidance", ""]
        feature_rules = rules(hub_dir, area)
        for record, rule in feature_rules:
            _, body = parse(record["path"])
            out += rule_lines(f"{record['id']}. {record.get('title', '')}" + (f" ({record['area']})" if record.get("area") else ""), body, rule)
            warnings += lint(record["id"], body_section(body, "Rule") or rule)
        if not feature_rules:
            out += ["None.", ""]
    known = noise(context)
    if known:
        out += ["## Repository noise", "", "Patterns that look wrong but are intentional in this repository; do not report them.", "", known, ""]
    return "\n".join(out).rstrip("\n") + "\n", warnings
