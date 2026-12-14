#!/usr/bin/env python3
"""The user's rules and the guidance file written from them.

A rule is a guidance record at one of three scopes (records.SCOPES). A feature
rule is a record of the hub. A branch rule and a repository rule are files of a
store of their own, named by their local id (GUIDE-k3f9xa2.md): the branch's in
the worktree's ledger, the repository's in its git common directory, which every
worktree of the repository shares.

The guidance file: Branch scope, the branch's Purpose and rules, the feature's active guidance, and the repository's Known noise.

Usage:
  guidance.py WORKTREE [--area A | --for BRIEF-4tn8|BRIEF-4tn8.4|BRIEF-4tn8.CHECK-1.Q-6] [--context REVIEW-CONTEXT.md] [--out FILE]
"""

import argparse, os, re, sys
from markdown_text import body_section, parse
from records import TRACKING, area_for, branch_notes, feature_rules, gist, hub, started


def with_text(record):
    """The record with its body and its rule: the Rule section, else the start of the body."""
    _, body = parse(record["path"])
    return {**record, "body": body, "rule": body_section(body, "Rule") or gist(record, limit=400)}


def active(rule_list, area=None):
    """The active rules of rule_list with their body and rule text, feature-wide
    first, filtered to an area plus the feature-wide ones when one is given."""
    record_list = [record for record in rule_list if record.get("status") == "active"]
    if area is not None:
        record_list = [record for record in record_list if not record.get("area") or record.get("area") == area]
    return [with_text(record) for record in sorted(record_list, key=lambda record: record.get("area", ""))]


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


def rule_lines(rule):
    return (
        [f"### {rule['heading']}", "", rule["rule"], ""]
        + labeled("Why", body_section(rule["body"], "Why"))
        + labeled("Applies to", body_section(rule["body"], "Applies to"))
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


def branch_scope_lines(purpose):
    return [
        "## Branch scope",
        "",
        branch_scope_rule(),
        "",
        "### Purpose",
        "",
        purpose or ("No branch notes in this worktree." if purpose is None else "The branch notes have no Purpose."),
        "",
    ]


def rule_section(title, rules):
    """A section of rules, each a dict of heading, label (what a warning names),
    body, and rule: its lines and the warnings about its rules."""
    lines, warnings = [f"## {title}", ""], []
    for rule in rules:
        lines += rule_lines(rule)
        warnings += lint(rule["label"], rule["rule"])
    return lines + ([] if rules else ["None.", ""]), warnings


def branch_rule(heading, body):
    return {"heading": heading, "label": "branch", "body": body, "rule": body}


def feature_rule(record):
    area = f" ({record['area']})" if record.get("area") else ""
    return {**record, "heading": f"{record['id']}. {record.get('title', '')}{area}", "label": record["id"]}


def guidance(worktree, area=None, context=None):
    purpose, branch_rules = branch_notes(worktree)
    hub_dir = hub(worktree)
    out = [
        "# Guidance",
        "",
        "These are the user's standing rules for this worktree, narrowest scope first: the branch, then the feature. A rule that cannot hold is raised, not silently broken.",
        "",
        *branch_scope_lines(purpose),
    ]
    sections = [("Branch guidance", [branch_rule(*rule) for rule in branch_rules])]
    if started(hub_dir):
        sections.append(("Feature guidance", [feature_rule(record) for record in rules(hub_dir, area)]))
    warnings = []
    for title, section_rules in sections:
        lines, section_warnings = rule_section(title, section_rules)
        out += lines
        warnings += section_warnings
    known = noise(context)
    if known:
        out += ["## Repository noise", "", "Patterns that look wrong but are intentional in this repository; do not report them.", "", known, ""]
    return "\n".join(out).rstrip("\n") + "\n", warnings


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("wt")
    parser.add_argument("--area")
    parser.add_argument("--for", dest="ref")
    parser.add_argument("--context")
    parser.add_argument("--out")
    args = parser.parse_args()
    if args.ref and args.area is not None:
        sys.exit("--for and --area both choose the area; give one")
    text, warnings = guidance(args.wt, area_for(args.wt, args.ref) if args.ref else args.area, args.context)
    for warning in warnings:
        print(warning, file=sys.stderr)
    if args.out:
        os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
        open(args.out, "w", encoding="utf-8").write(text)
        print(args.out)
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
