"""The guidance file: Branch scope, the branch's Purpose and rules, the feature's active guidance, and the repository's Known noise."""

import os, re
from markdown_text import body_section
from records import TRACKING, branch_notes, gist, hub, parse, records, started


def rules(hub_dir, area=None):
    """Active guidance as (record, rule) pairs, feature-wide first, filtered
    to an area plus the feature-wide ones when one is given."""
    record_list = [record for record in records(hub_dir) if record.get("type") == "guidance" and record.get("status") == "active"]
    if area is not None:
        record_list = [record for record in record_list if not record.get("area") or record.get("area") == area]
    return [(record, gist(record, limit=400)) for record in sorted(record_list, key=lambda record: record.get("area", ""))]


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
