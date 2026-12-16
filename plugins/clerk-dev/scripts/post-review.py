#!/usr/bin/env python3
import argparse, datetime, json, os, re, shlex, subprocess, sys
from typing import NamedTuple
import ids
import gh_api
from gitutil import is_ancestor
import run_files as rf
from record_files import ROUTING, plugin_version
from loading import load_script, readable
from markdown_text import plural
from records import feature_ids, joined, phrase_of, phrases, read_plain_names

pc = load_script("pr-comments.py")

VERDICTS = {"comment": "COMMENT", "request-changes": "REQUEST_CHANGES", "approve": "APPROVE"}
CONFIRMED_VERDICTS = {"request-changes": "request changes", "approve": "approve"}
DEFAULT_BODY = "Comments from my review of this pull request."
HOW_REVIEWED = ("<!-- how reviewed: start -->", "<!-- how reviewed: end -->")
SUMMARY_FOLD = ("<details><summary>How the change was reviewed</summary>", "</details>")
RANGE_LINE = re.compile(r"^Reviewed (?:`[^`\n]+`|the \d+ commits? since the last review)")
WHOLE_CHANGE = "**Whole change**: how the parts fit together, and what's left unfinished"
NOT_RUN_CAUSES = {"quick": "quick review", "removed": "left out for this review"}
NUMBER_WORDS = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine")
BLOCK_START = re.compile(r"^\s{0,3}(#|>|\||[-*+]\s|\d+[.)]\s)")
SUGGESTION = re.compile(r"^(\s*(?:`{3,}|~{3,}))suggestion\b", re.M)
LINE_KINDS = ("line", "range")
PULL_URL = re.compile(r"/([^/\s]+)/([^/\s]+)/pull/(\d+)/?$")
TARGET_PR = re.compile(r"^(?:pr\s*)?#?(\d+)$", re.I)
INTERNAL = [
    ("a .clerk-dev path", re.compile(r"\.clerk-dev\b")),
    ("a home-directory path", re.compile(r"(?<![\w.])(?:~|/Users/[^/\s`]+|/home/[^/\s`]+)/")),
    ("a confidence", re.compile(r"\bconfidence\b", re.I)),
    ("a lens", re.compile(r"\blens(?:es)?\b", re.I)),
    ("a merged id", re.compile(r"\bmerged id\b", re.I)),
    ("a run label", re.compile(r"\b\d{8}-\d{4}\b")),
]
SECRETS = [
    ("a private key", re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")),
    ("a GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,})")),
    ("an API key", re.compile(r"\b(?:sk-[A-Za-z0-9_-]{20,}|xox[abposr]-[A-Za-z0-9-]{10,})")),
    ("an AWS access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
]
SUSPECT_RUNS = [
    ("a long hex run", re.compile(r"(?<![0-9A-Fa-f])[0-9A-Fa-f]{41,}(?![0-9A-Fa-f])")),
    ("a long base64 run", re.compile(r"(?<![\w+/=-])(?=[\w+/-]*[A-Z])(?=[\w+/-]*[a-z])(?=[\w+/-]*\d)[\w+/-]{40,}={0,2}")),
]
MENTION = re.compile(r"(?<![\w/@])@([A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?(?:/[\w-]+)?)")
ISSUE_REFERENCE = re.compile(r"(?<![\w&/])#(\d+)\b")
LINKED = [
    (MENTION, "@", "mentions {}; GitHub notifies them"),
    (ISSUE_REFERENCE, "#", "names {}; GitHub links each to that issue or pull request of the repository"),
]
CROSS_REFERENCE = re.compile(r"\{#\d+\}")
CODE_SPAN = re.compile(r"(?<![`\\])(`+)(?!`)((?:(?!\n[ \t]*\n).)+?)(?<!`)\1(?!`)", re.S)


class UnexpectedReply(SystemExit):
    pass


FAILURES = (gh_api.GhError, Exception)


class Ref(str):
    def __new__(cls, name, key):
        ref = super().__new__(cls, f"{{{name}.{key}}}")
        ref.name, ref.key = name, key
        return ref


ADD_THREAD = """mutation($pullRequestReviewId:ID!,$path:String!,$body:String!,$subjectType:PullRequestReviewThreadSubjectType,
$line:Int,$side:DiffSide,$startLine:Int,$startSide:DiffSide){addPullRequestReviewThread(input:{
pullRequestReviewId:$pullRequestReviewId,path:$path,body:$body,subjectType:$subjectType,
line:$line,side:$side,startLine:$startLine,startSide:$startSide}){thread{id comments(first:1){nodes{id databaseId url}}}}}"""
UPDATE_COMMENT = """mutation($pullRequestReviewCommentId:ID!,$body:String!){updatePullRequestReviewComment(input:{
pullRequestReviewCommentId:$pullRequestReviewCommentId,body:$body}){pullRequestReviewComment{id url}}}"""
DELETE_COMMENT = """mutation($id:ID!){deletePullRequestReviewComment(input:{id:$id}){clientMutationId}}"""
ADD_REPLY = """mutation($pullRequestReviewThreadId:ID!,$body:String!){addPullRequestReviewThreadReply(input:{
pullRequestReviewThreadId:$pullRequestReviewThreadId,body:$body}){comment{databaseId url author{login}}}}"""
RESOLVE_THREAD = """mutation($threadId:ID!){resolveReviewThread(input:{threadId:$threadId}){thread{isResolved}}}"""


def answer_of(data, mutation):
    return (data or {}).get(mutation) or {}


def thread_result(data):
    thread = answer_of(data, "addPullRequestReviewThread").get("thread") or {}
    nodes = (thread.get("comments") or {}).get("nodes") or []
    if not nodes:
        raise UnexpectedReply("GitHub's answer named no new comment")
    comment = nodes[0]
    return {"thread_id": thread["id"], "comment_id": comment["databaseId"], "comment_node": comment["id"], "url": comment["url"]}


def reply_result(data):
    comment = answer_of(data, "addPullRequestReviewThreadReply").get("comment")
    if not comment:
        raise UnexpectedReply("GitHub's answer named no reply")
    return {"comment_id": comment["databaseId"], "url": comment["url"], "login": pc.login(comment)}


def resolve_result(data):
    return {"resolved": bool((answer_of(data, "resolveReviewThread").get("thread") or {}).get("isResolved"))}


MUTATIONS = {
    "addPullRequestReviewThread": (ADD_THREAD, thread_result),
    "updatePullRequestReviewComment": (UPDATE_COMMENT, lambda data: data),
    "deletePullRequestReviewComment": (DELETE_COMMENT, lambda data: data),
    "addPullRequestReviewThreadReply": (ADD_REPLY, reply_result),
    "resolveReviewThread": (RESOLVE_THREAD, resolve_result),
}


def unwrap(text):
    out, joinable = [], False
    for line, code in rf.fenced_lines(text.strip("\n").split("\n")):
        if code:
            joinable = False
            out.append(line)
            continue
        if not line.strip():
            joinable = False
            out.append("")
            continue
        if joinable and not BLOCK_START.match(line):
            out[-1] = out[-1].rstrip() + " " + line.strip()
        else:
            out.append(line)
        joinable = not line.lstrip().startswith(("#", "|"))
    return "\n".join(out)


def prose(text):
    return CODE_SPAN.sub(" ", "\n".join("" if code else line for line, code in rf.fenced_lines(text.split("\n"))))


def local_paths(*dirs):
    found = {os.path.expanduser("~")} | {norm(directory) for directory in dirs for norm in (os.path.abspath, os.path.realpath)}
    return sorted((path for path in found if len(path.rstrip("/")) > 1), key=len, reverse=True)


def matches_in(patterns, text):
    return [(what, match.group(0)) for what, regex in patterns for match in [regex.search(text)] if match]


def looks_like(what, found):
    return f"what looks like {what}: {found[:12]}..."


def screen(text, ctx):
    local, known = ctx["local"], ctx["known"]
    path, token = next((local_path for local_path in local if local_path in text), None), CROSS_REFERENCE.search(text)
    secret = next(iter(matches_in(SECRETS, text)), None)
    problem = (
        f"its text holds {looks_like(*secret)}"
        if secret
        else f"its text names a local path of this machine ({path})"
        if path
        else f"its text holds a cross-reference token of the review ({token.group(0)})"
        if token
        else None
    )
    warnings = [f"the text names {what}: {found}" for what, found in matches_in(INTERNAL, text)]
    warnings += [f"the text names a plugin id: {found}" for found in ids.cited(text, known)[:1]]
    warnings += [f"the text holds {looks_like(what, found)}" for what, found in matches_in(SUSPECT_RUNS, text)]
    plain = prose(text)
    for regex, lead, says in LINKED:
        found = sorted(set(regex.findall(plain)))
        if found:
            warnings.append("the text " + says.format(", ".join(lead + found_path for found_path in found)))
    return problem, warnings


def outgoing(text, plain):
    sent = unwrap(text)
    return (SUGGESTION.sub(r"\1", sent), True) if plain and SUGGESTION.search(sent) else (sent, False)


HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def hunk_counts(match):
    return int(match.group(1)), int(match.group(2) or 1), int(match.group(3)), int(match.group(4) or 1)


def git_diff(repo, *args):
    result = subprocess.run(["git", "-C", repo, "diff", "--no-color", "--no-ext-diff", *args], capture_output=True)
    return result.returncode, result.stdout.decode("utf-8", "replace"), result.stderr.decode("utf-8", "replace").strip()


def pr_patch(repo, base, reviewed):
    code, patch, err = git_diff(repo, "--src-prefix=a/", "--dst-prefix=b/", base, reviewed)
    if code:
        sys.exit(f"nothing sent; git could not diff the pull request at {reviewed[:9]} in {repo}: {err}")
    return patch


def read_hunks(patch):
    hunks, path, old_left, new_left = {}, None, 0, 0
    for raw in patch.split("\n"):
        if old_left > 0 or new_left > 0:
            if raw.startswith("\\"):
                continue
            if not raw.startswith("+"):
                old_left -= 1
            if not raw.startswith("-"):
                new_left -= 1
            continue
        if raw.startswith("+++ "):
            path = None if raw[4:].strip() == "/dev/null" else re.sub(r"^b/", "", raw[4:].strip())
            continue
        match = HUNK.match(raw)
        if match and path:
            _, old_left, start, new_left = hunk_counts(match)
            if new_left:
                hunks.setdefault(path, []).append((start, start + new_left - 1))
    return hunks


def edits_since(repo, found, reviewed, path):
    code, patch, _ = git_diff(repo, "-U0", "--no-renames", found, reviewed, "--", path)
    lines = patch.split("\n")
    if code or "--- /dev/null" in lines:
        return None
    return [hunk_counts(match) for match in map(HUNK.match, lines) if match]


def shifted(edits, line, end):
    shift = 0
    for old_start, old_count, _, new_count in edits:
        last = old_start + old_count - 1 if old_count else old_start
        if old_count and old_start <= end and line <= last:
            return None
        if not old_count and line <= old_start < end:
            return None
        if last < line:
            shift += new_count - old_count
    return line + shift, end + shift


def found_lines(repo, found, reviewed, path, line, end):
    if rf.same_commit(found, reviewed):
        return (line, end), None
    where = f"{path}:{rf.line_span(line, end)}"
    edits = edits_since(repo, found, reviewed, path) if found else None
    if edits is None:
        return None, f"{where} was found on a commit this clone cannot compare with the reviewed {reviewed[:9]}"
    now = shifted(edits, line, end)
    return now, None if now else f"the code at the found lines ({where} on {found[:9]}) changed since"


def nearest_lines(hunks, line, end):
    for hunk_start, hunk_end in hunks:
        if hunk_start <= line and end <= hunk_end:
            return (line, end), False
    hunk_start, hunk_end = min(hunks, key=lambda hunk: max(0, hunk[0] - end, line - hunk[1]))
    first_line, last_line = max(line, hunk_start), min(end, hunk_end)
    if first_line > last_line:
        first_line = last_line = hunk_start if hunk_start > end else hunk_end
    return (first_line, last_line), True


def anchor(kind, path="", line=None, end_line=None):
    return {"kind": kind, "path": path, "line": line, "end_line": end_line}


def resolve(entry, note, files, hunks, lines_now):
    where = rf.located(entry, note)
    if where is None:
        return anchor("body", entry.get("file", "")), None, None
    path, line, end = where
    if not path:
        return anchor("body"), "fallback: no file; sent in the review body", None
    if path not in files:
        return None, None, f"its file {path} is not in the pull request"
    if line is None:
        return anchor("file", path), None, None
    now, changed = lines_now(path, *sorted((line, end or line)))
    if changed:
        return anchor("file", path), f"fallback: {changed}; sent on the file", None
    line, end = now
    if not hunks.get(path):
        return anchor("file", path), f"fallback: {path} has no lines in the reviewed diff; sent on the file", None
    (first_line, last_line), moved = nearest_lines(hunks[path], line, end)
    moved_to = f"fallback: {path}:{rf.line_span(line, end)} is outside the diff; moved to {rf.line_span(first_line, last_line)}" if moved else None
    return anchor("line" if first_line == last_line else "range", path, first_line, last_line), moved_to, None


def on_github(row, ctx):
    return row["review_id"] in ctx["review_ids"] if row["kind"] == "body" else row["comment_id"] in ctx["comment_ids"]


def row_anchor(row):
    num = lambda value: int(value) if value else None
    return anchor(row["kind"], row.get("path", ""), num(row.get("line")), num(row.get("end_line")))


def findings(run):
    return {entry["id"]: entry for entry in rf.read_findings(run)}


def item_head(mid, finding_of, found, titles):
    return {"id": mid, "label": rf.numbered(mid, finding_of), "title": rf.title_of(found[mid], titles) if mid in found else "(not in merged.md)"}


def refuse_problems(outcome, problems):
    blocked = [f"{name}: {problem}" for name, problem in problems if problem]
    if blocked:
        sys.exit(f"{outcome}; " + "; ".join(blocked))


def refuse_blocked(items):
    refuse_problems("nothing sent", ((item["label"], item["problem"]) for item in items))


def print_warnings(label, warnings):
    if warnings:
        print("\n".join([label, *warning_lines(warnings)]), file=sys.stderr)


def drafted_elsewhere(item, entry, reviewed):
    return item["action"] == "new" and entry is not None and rf.code_moved(item["row"], rf.drafted_for(entry, item["note"], reviewed))


SENDS = ("new", "update")
RECORDS = (*SENDS, "adopt")


def pending_id(ctx):
    return str(ctx["pending"]["id"]) if ctx["pending"] else ""


def pending_comments(ctx):
    return (ctx["pending"] or {}).get("comments") or {}


def published(item, ctx):
    row = item["row"]
    if item["action"] != "update":
        return False
    return row["review_id"] != pending_id(ctx) if row["kind"] == "body" else int(row["comment_id"]) not in pending_comments(ctx)


def submitted_review(item):
    return item["row"]["review_id"] if item["published"] and item["row"]["kind"] == "body" else None


def recorded_comments(rows):
    return {row["comment_id"] for row in rows.values() if row.get("comment_id")}


def in_pending_review(ctx):
    return [comment for comment in ctx["comments"] if comment["id"] in pending_comments(ctx)]


def own_drafts(ctx, rows):
    ours = recorded_comments(rows)
    return [comment for comment in in_pending_review(ctx) if str(comment["id"]) not in ours]


def draft_place(comment):
    line = comment.get("line") or comment.get("original_line")
    return comment.get("path", "") + (f":{line}" if line else "")


def draft_line(comment):
    first = (comment.get("body") or "").strip().partition("\n")[0]
    return f"  {draft_place(comment)}: {first}"


def own_draft_lines(drafts):
    return ["your own drafts in this pending review; submitting publishes them too:", *map(draft_line, drafts)] if drafts else []


def holds(comment, anchor, text):
    on_anchor = comment.get("subject_type") == "file" if anchor["kind"] == "file" else anchor["end_line"] in (comment.get("line"), comment.get("original_line"))
    return comment.get("path") == anchor["path"] and on_anchor and comment.get("body") == text


def written_by(comment, login):
    return (comment.get("user") or {}).get("login") == login


def already_on_github(item, ctx, taken):
    anchor = item["anchor"]
    if item["action"] != "new" or not anchor or anchor["kind"] == "body":
        return None
    return next(
        (
            comment
            for comment in ctx["comments"]
            if str(comment["id"]) not in taken and written_by(comment, ctx["viewer"]) and holds(comment, anchor, item["text"])
        ),
        None,
    )


def lines_now_for(run, mid, note, repo, reviewed):
    found = reviewed if rf.placement(note) else rf.found_on(run, mid)
    return lambda path, line, end: found_lines(repo, found, reviewed, path, line, end)


class Planning(NamedTuple):
    run: str
    ctx: dict
    hunks: dict
    reviewed: str
    repo: str
    ins: dict
    rows: dict
    finding_of: dict
    found: dict
    sections: dict
    titles: dict
    taken: set
    groups: dict


def place_item(planning, mid, entry, row, note, gone):
    if row.get("kind") and not gone:
        return row_anchor(row), None, None, "skip" if row["state"] == "posted" else "update"
    if entry is None:
        return None, None, "it is not in merged.md", "new"
    if rf.mf.is_credit(entry) and planning.sections.get(mid) != "credit":
        clear = f"; clear its Post with --instruct {planning.finding_of[mid]}=none" if mid in planning.finding_of else ""
        return None, None, f"it is a credit the report no longer shows{clear}", "new"
    where, fallback, problem = resolve(
        entry, note, planning.ctx["files"], planning.hunks, lines_now_for(planning.run, mid, note, planning.repo, planning.reviewed)
    )
    return where, fallback, problem, "new"


def lead_problem(planning, mid, lead):
    row = planning.rows.get(lead, {})
    if rf.has_comment(row) and on_github(row, planning.ctx):
        return None
    named_lead = rf.numbered(lead, planning.finding_of)
    unmark = f"mark it Post or --ungroup {rf.numbered(mid, planning.finding_of)}"
    if planning.ins.get(lead, {}).get("choice") != "post":
        return f"its lead, {named_lead}, is not marked Post; {unmark}"
    if lead not in planning.found:
        return f"its lead, {named_lead}, is not in merged.md; --ungroup {rf.numbered(mid, planning.finding_of)}"
    return None


def covered_item(planning, mid, lead):
    return {
        **item_head(mid, planning.finding_of, planning.found, planning.titles),
        "action": "covered",
        "lead": rf.numbered(lead, planning.finding_of),
        "problem": lead_problem(planning, mid, lead),
        "warnings": [],
        "published": False,
        "existing": None,
    }


def plan_item(planning, mid):
    lead = rf.lead_of(planning.groups, mid)
    if lead is not None:
        return covered_item(planning, mid, lead)
    ctx = planning.ctx
    entry, row, note = planning.found.get(mid), planning.rows.get(mid, {}), planning.ins[mid].get("note", "")
    item = {**item_head(mid, planning.finding_of, planning.found, planning.titles), "note": note, "row": row, "fallback": None, "problem": None, "gone": None}
    if row.get("kind") and not on_github(row, ctx):
        item["gone"] = f"its earlier comment is no longer on GitHub (review {row['review_id']}); --post posts it again"
    item["anchor"], item["fallback"], item["problem"], item["action"] = place_item(planning, mid, entry, row, note, item["gone"])
    raw = rf.posted_text(planning.run, mid)
    if not raw:
        item["problem"] = item["problem"] or "it has no posted text"
    if item["action"] != "skip" and rf.stale_text(row, note):
        item["problem"] = item["problem"] or "its posted text is to be redrafted; the note changed"
    item["moved"] = drafted_elsewhere(item, entry, planning.reviewed)
    plain = bool(item["fallback"]) or item["moved"] or (item["anchor"] or {}).get("kind") not in LINE_KINDS
    item["text"], item["downgraded"] = outgoing(raw, plain)
    problem, item["warnings"] = screen(item["text"], ctx)
    item["problem"] = item["problem"] or problem
    item["published"] = published(item, ctx)
    item["submitted"], item["existing"] = submitted_review(item), already_on_github(item, ctx, planning.taken)
    if item["existing"]:
        item["action"] = "adopt"
        planning.taken.add(str(item["existing"]["id"]))
    return item


def plan_items(run, ctx, hunks, reviewed, repo):
    instructions, rows, finding_of = rf.read_instructions(run), rf.read_posted(run), rf.read_numbers(run)
    planning = Planning(
        run=run,
        ctx=ctx,
        hunks=hunks,
        reviewed=reviewed,
        repo=repo,
        ins=instructions,
        rows=rows,
        finding_of=finding_of,
        found=findings(run),
        sections=rf.read_sections(run),
        titles=rf.report_titles(run),
        taken=recorded_comments(rows),
        groups=rf.read_groups(run),
    )
    posting = rf.in_number_order((candidate for candidate, instruction in instructions.items() if instruction.get("choice") == "post"), finding_of)
    return [plan_item(planning, mid) for mid in posting]


def review_head(run):
    head = rf.read_text(rf.review_text_path(run))
    return unwrap(head) if head else ""


def our_texts(run):
    groups = rf.read_groups(run)
    posting = [mid for mid, instruction in rf.read_instructions(run).items() if instruction.get("choice") == "post" and mid not in groups]
    return [DEFAULT_BODY, outside_block(review_head(run))[0], *(outgoing(rf.posted_text(run, mid), True)[0] for mid in posting)]


def before_ours(body, ours):
    return body[: min((position for position in (body.find(text) for text in ours if text) if position >= 0), default=len(body))].strip()


def kept_body(run, ctx):
    pending = ctx["pending"]
    if not pending:
        return ""
    if str(pending["id"]) in rf.own_reviews(run, rf.read_posted(run)):
        return rf.kept_body_text(run, pending["id"])
    return before_ours(outside_block(pending.get("body") or "")[0], our_texts(run))


def holds_our_body(run, ctx, rows):
    if ctx["pending"]:
        return str(ctx["pending"]["id"]) in rf.own_reviews(run, rows)
    return bool(rf.kept_body_ids(run, rf.RUN_STATES) & ctx["review_ids"])


def review_body(run, rows, review_id, kept):
    parts = [part for part in (kept, review_head(run)) if part] or [DEFAULT_BODY]
    for mid in sorted(rows):
        row = rows[mid]
        if row.get("kind") == "body" and str(row.get("review_id")) == str(review_id):
            text = outgoing(rf.posted_text(run, mid), True)[0]
            parts.append((f"**`{row['path']}`**\n\n" if row.get("path") else "") + text)
    return "\n\n".join(parts)


def spelled(number):
    return NUMBER_WORDS[number] if number < len(NUMBER_WORDS) else str(number)


def commits_between(repo, base, head):
    result = subprocess.run(["git", "-C", repo, "rev-list", "--count", f"{base}..{head}"], capture_output=True, text=True)
    return int(result.stdout) if result.returncode == 0 and result.stdout.strip().isdigit() else None


def commits_since_last_review(run, repo, target):
    prev = rf.previous_run(run)
    if not (prev and os.path.isdir(prev) and rf.same_commit(target.base, rf.reviewed_head(prev)) and is_ancestor(repo, target.base, target.head)):
        return None
    return commits_between(repo, target.base, target.head)


def range_line(run, repo, parts):
    target = rf.read_target(run)
    if not (target.base and target.head):
        sys.exit("nothing rendered; target.txt has no BASE and HEAD lines")
    span, files = f"`{target.base[:7]}..{target.head[:7]}`", plural(len(rf.included_files(run)), "file")
    since = commits_since_last_review(run, repo, target)
    reviewed = f"Reviewed the {plural(since, 'commit')} since the last review ({span}, {files})" if since else f"Reviewed {span} ({files})"
    return f"{reviewed}, " + (f"in {plural(len(parts), 'part', spelled)} plus a pass over the whole change." if parts else "as one piece.")


def in_name_order(names, lenses):
    rank = {lens: position for position, lens in enumerate(names)}
    return sorted(dict.fromkeys(lens for lens in lenses if lens != "credit"), key=lambda lens: rank.get(lens, len(rank)))


def entry(head, lines):
    return "\n".join([head, *(f"- {line}" for line in lines if line)])


def one_line(text):
    return " ".join(text.split()).replace("<!--", "&lt;!--")


def in_sentence(label):
    return label if label[:2].isupper() else label[:1].lower() + label[1:]


def part_label(slices, name):
    return one_line(rf.label_of(slices, name))


def seams_line(slices):
    crossings = [
        f"{in_sentence(part_label(slices, seam.source))} to {in_sentence(part_label(slices, seam.target))} ({one_line(seam.crosses)})" for seam in slices.seams
    ]
    return "Checked between parts: " + ", ".join(crossings) if crossings else ""


def part_entry(names, slices, instances, name):
    summary = one_line(slices.by_name[name].summary)
    head = f"**{part_label(slices, name)}**" + (f": {summary}" if summary else "")
    return entry(head, [phrases(names, in_name_order(names, (instance.lens for instance in instances if instance.scope == name)))])


def whole_change_entry(names, slices, instances):
    whole = in_name_order(names, (instance.lens for instance in instances if instance.scope == "all" or not slices.order))
    return entry(WHOLE_CHANGE, [phrases(names, whole), seams_line(slices)])


def described(names, lens):
    return ": ".join(filter(None, (phrase_of(names, lens), names[lens].description if lens in names else "")))


def legend(names, instances):
    ran = in_name_order(names, (instance.lens for instance in instances))
    return entry("**Focuses**", [described(names, lens) for lens in ran]) if ran else ""


def not_run_line(run, names):
    cut = {not_run.lens: NOT_RUN_CAUSES[not_run.cause] for not_run in rf.read_not_run(run) if not_run.cause in NOT_RUN_CAUSES}
    return "Not run: " + ", ".join(f"{phrase_of(names, lens)} ({cut[lens]})" for lens in in_name_order(names, cut)) + "." if cut else ""


def assisted_by_line():
    version = plugin_version()
    return f"<sub>Review assisted by Matthias' clerk-dev{f' {version}' if version else ''}</sub>"


def how_reviewed(run, names, slices):
    instances = rf.read_instances(run)
    if instances is None:
        sys.exit(f"nothing rendered; {run} has no plan.md")
    entries = [*(part_entry(names, slices, instances, name) for name in slices.order), whole_change_entry(names, slices, instances)]
    return "\n\n".join(
        [
            HOW_REVIEWED[0],
            SUMMARY_FOLD[0],
            *entries,
            *filter(None, [legend(names, instances), not_run_line(run, names)]),
            SUMMARY_FOLD[1],
            assisted_by_line(),
            HOW_REVIEWED[1],
        ]
    )


def without_fold(text):
    _, closed, rest = text.partition(SUMMARY_FOLD[1])
    return rest.strip() if closed and text.startswith(SUMMARY_FOLD[0]) else text


def outside_block(text):
    start = text.find(HOW_REVIEWED[0])
    if start < 0:
        return text, ""
    above, _, last = text[:start].rstrip().rpartition("\n\n")
    above = (above if RANGE_LINE.match(last) else text[:start]).strip()
    after = text[start + len(HOW_REVIEWED[0]) :]
    end = after.find(HOW_REVIEWED[1])
    if end < 0:
        return "\n\n".join(filter(None, [above, without_fold(after.strip())])), ""
    return above, after[end + len(HOW_REVIEWED[1]) :].strip()


def render_body(run, repo):
    path, slices = rf.review_text_path(run), rf.read_slices(run)
    above, below = outside_block(rf.read_text(path))
    rendered = [range_line(run, repo, slices.order), how_reviewed(run, read_plain_names(ROUTING), slices)]
    rf.write_text(path, "\n\n".join(filter(None, [above, *rendered, below])) + "\n")
    print(f"wrote {path}", file=sys.stderr)


def result_key(mid):
    return f"finding{mid}"


def pulls_path(ctx):
    return f"repos/{ctx['owner']}/{ctx['name']}/pulls/{ctx['pr']}"


def thread_call(item, review_node):
    anchor = item["anchor"]
    variables = {"pullRequestReviewId": review_node, "path": anchor["path"], "body": item["text"]}
    if anchor["kind"] == "file":
        variables["subjectType"] = "FILE"
    else:
        variables.update(subjectType="LINE", line=anchor["end_line"], side="RIGHT")
    if anchor["kind"] == "range":
        variables.update(startLine=anchor["line"], startSide="RIGHT")
    return {"graphql": "addPullRequestReviewThread", "variables": variables, "finding": item["id"], "as": result_key(item["id"])}


def update_call(ctx, item):
    comment = int(item["row"]["comment_id"])
    node = pending_comments(ctx).get(comment)
    if node:
        return {"graphql": "updatePullRequestReviewComment", "finding": item["id"], "variables": {"pullRequestReviewCommentId": node, "body": item["text"]}}
    return {"method": "PATCH", "path": f"repos/{ctx['owner']}/{ctx['name']}/pulls/comments/{comment}", "fields": {"body": item["text"]}, "finding": item["id"]}


def placed(anchor, review_id):
    return {
        "kind": anchor["kind"],
        "path": anchor["path"],
        "line": str(anchor["line"] or ""),
        "end_line": str(anchor["end_line"] or ""),
        "side": "RIGHT" if anchor["kind"] in LINE_KINDS else "",
        "review_id": review_id,
    }


def existing_ids(comment):
    return {"thread_id": "", "comment_id": str(comment["id"]), "url": comment.get("html_url", "")}


def sent_ids(item):
    if item["anchor"]["kind"] == "body":
        return {"thread_id": "", "comment_id": "", "url": Ref("review", "html_url")}
    return {k: Ref(result_key(item["id"]), k) for k in ("thread_id", "comment_id", "url")}


def planned_rows(rows, sending, review_id, today):
    out = dict(rows)
    for item in sending:
        anchor, row = item["anchor"], item["row"]
        new = {"state": "posted", "date": today, "note": row.get("note", item["note"])}
        if item["action"] == "adopt":
            new.update(placed(anchor, str(item["existing"].get("pull_request_review_id") or "")), **existing_ids(item["existing"]))
        elif item["action"] == "new" or (anchor["kind"] == "body" and not item["submitted"]):
            new.update(placed(anchor, review_id), **sent_ids(item))
        out[item["id"]] = {**row, **new}
    return out


def submitted_ids(sending):
    return sorted({item["submitted"] for item in sending if item["submitted"]})


def submitted_label(review_id):
    return f"body of submitted review {review_id}"


def submitted_body(run, rows, review_id):
    return review_body(run, rows, review_id, rf.kept_body_text(run, review_id))


def comment_updates(ctx, sending):
    return [update_call(ctx, item) for item in sending if item["action"] == "update" and item["anchor"]["kind"] != "body"]


def post_calls(ctx, sending, body, reviewed):
    base, pending = pulls_path(ctx), ctx["pending"]
    calls = [] if pending else [{"method": "POST", "path": f"{base}/reviews", "fields": {"commit_id": reviewed, "body": body}, "as": "review"}]
    review_node = pending["node_id"] if pending else Ref("review", "node_id")
    calls += [thread_call(item, review_node) for item in sending if item["action"] == "new" and item["anchor"]["kind"] != "body"]
    calls += comment_updates(ctx, sending)
    if pending:
        calls.append({"method": "PUT", "path": f"{base}/reviews/{pending['id']}", "fields": {"body": body}})
    return calls


def published_calls(run, ctx, picked, rows):
    bodies = [
        {
            "method": "PUT",
            "path": f"{pulls_path(ctx)}/reviews/{rid}",
            "body_of": rid,
            "fields": {"body": checked(submitted_label(rid), submitted_body(run, rows, rid), ctx)},
        }
        for rid in submitted_ids(picked)
    ]
    return comment_updates(ctx, picked) + bodies


def resolve_refs(value, results):
    if isinstance(value, dict):
        return {k: resolve_refs(v, results) for k, v in value.items()}
    return results[value.name][value.key] if isinstance(value, Ref) else value


def send(call, results, repo):
    if "graphql" in call:
        query, shape = MUTATIONS[call["graphql"]]
        return shape((gh_api.graphql(query, resolve_refs(call["variables"], results), repo) or {}).get("data"))
    return gh_api.rest(call["method"], call["path"], resolve_refs(call.get("fields", {}), results), repo)


def finding_name(call, items):
    return items[call["finding"]]["label"]


def row_url(call, items):
    return items[call["finding"]]["row"].get("url", "")


def is_thread(call):
    return call.get("graphql") == "addPullRequestReviewThread"


def undo_of(call, results, items):
    if is_thread(call):
        added = results[call["as"]]
        return {
            "graphql": "deletePullRequestReviewComment",
            "variables": {"id": added["comment_node"]},
        }, f"{finding_name(call, items)}'s comment {added['url']}"
    if call.get("as") == "review":
        return {"method": "DELETE", "path": f"{call['path']}/{results['review']['id']}"}, f"pending review {results['review']['id']}"
    if "body_of" in call:
        return None, f"the {submitted_label(call['body_of'])}, which keeps its new text"
    return None, f"{finding_name(call, items)}'s comment {row_url(call, items)}, which keeps its new text"


def pending_now(call, repo):
    try:
        return next((review for review in gh_api.rest_list(call["path"], repo) if review["state"] == "PENDING"), None)
    except FAILURES:
        return None


def began_review(call, repo):
    found = pending_now(call, repo)
    left = f" (pending review {found['id']} is on the pull request now and was left as it is, since it may be one started elsewhere)" if found else ""
    return "a pending review this batch began" + left


def unknown_of(call, results, items, ctx, repo):
    if call.get("as") == "review":
        return began_review(call, repo)
    if is_thread(call):
        return f"{finding_name(call, items)}'s comment on pending review {(ctx['pending'] or results.get('review') or {}).get('id', '')}"
    if "finding" in call:
        return f"{finding_name(call, items)}'s new text on its comment {row_url(call, items)}"
    return f"{call.get('method', '')} {call.get('path', '')}"


def recover(call, results, repo, ctx):
    if not (is_thread(call) and ctx["pending"]):
        return None
    variables, known = call["variables"], set(ctx["pending"]["comments"]) | {result.get("comment_id") for result in results.values()}
    found = next(
        (
            comment
            for comment in gh_api.rest_list(f"{pulls_path(ctx)}/reviews/{ctx['pending']['id']}/comments", repo)
            if comment["id"] not in known and comment["path"] == variables["path"] and comment["body"] == variables["body"]
        ),
        None,
    )
    return found and {"comment_id": found["id"], "comment_node": found["node_id"], "url": found["html_url"]}


def found_by(call, results, repo, ctx):
    try:
        return recover(call, results, repo, ctx)
    except FAILURES:
        return None


def without_threads(entries):
    return [(comment, warning) for comment, warning in entries if not is_thread(comment)]


def rollback(done, results, repo, items, ctx, inflight):
    maybe = []
    found = found_by(inflight, results, repo, ctx)
    if found:
        results[inflight["as"]] = found
        done = [*done, inflight]
    else:
        maybe.append((inflight, unknown_of(inflight, results, items, ctx, repo)))
    left = []
    for call in reversed(done):
        undo, what = undo_of(call, results, items)
        if undo is None:
            left.append((call, what))
            continue
        try:
            send(undo, results, repo)
        except FAILURES as err:
            left.append((call, f"{what} (could not delete it: {err})"))
            continue
        if call.get("as") == "review":
            left, maybe = without_threads(left), without_threads(maybe)
    kept, unsure = "; ".join(description for _, description in reversed(left)), "; ".join(description for _, description in maybe)
    parts = (["rolled back"] if done else []) + ([f"still on GitHub: {kept}"] if kept else [])
    parts += [f"possibly on GitHub: {unsure}"] if unsure else []
    if done and not (kept or unsure):
        parts.append("nothing from this batch is left on GitHub")
    return "; ".join(parts + ["posted.tsv is unchanged"])


def execute(calls, repo, ctx, items=()):
    results, done = {}, []
    stop = lambda: rollback(done, results, repo, {item["id"]: item for item in items}, ctx, calls[len(done)])
    try:
        for call in calls:
            result = send(call, results, repo)
            if "as" in call:
                results[call["as"]] = result
            done.append(call)
    except gh_api.GhError as err:
        sys.exit(f"{err}\nGitHub answered with an error; {stop()}")
    except UnexpectedReply as err:
        sys.exit(f"{err}\nthe batch stopped; {stop()}")
    except BaseException:
        print(f"the batch stopped; {stop()}", file=sys.stderr)
        raise
    return results


def write_payload(run, calls):
    os.makedirs(os.path.join(run, "posted"), exist_ok=True)
    path = os.path.join(run, "posted", "payload.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"calls": calls}, f, indent=1)
    print(f"dry run: wrote {len(calls)} calls to {path}", file=sys.stderr)


def reviewed_commit(run, repo):
    head = rf.reviewed_head(run) or sys.exit("target.txt has no HEAD line")
    return head if len(head) == 40 else full_sha(head, repo)


def full_sha(commit, repo):
    result = subprocess.run(["git", "rev-parse", "--verify", "--quiet", f"{commit}^{{commit}}"], cwd=repo, capture_output=True, text=True)
    return result.stdout.strip() or sys.exit(f"target.txt names commit {commit}, which git does not find in {repo}")


def recorded_pr(run):
    number, url = (rf.read_text(os.path.join(run, "pr", "pr.txt")).split("\t") + [""])[:2]
    target = rf.read_target(run).target
    match = PULL_URL.search(url.strip()) or PULL_URL.search(target)
    if match:
        return int(match.group(3)), f"{match.group(1)}/{match.group(2)}"
    match = TARGET_PR.match(number.strip()) or TARGET_PR.match(target)
    return (int(match.group(1)) if match else None), None


def branch_pr(repo):
    try:
        return gh_api.pr_number(repo)
    except gh_api.GhError:
        return None


def reviewed_pr(repo, run, asked):
    number, reviewed_repo = recorded_pr(run)
    known = number or branch_pr(repo)
    if asked and known and asked != known:
        sys.exit(f"nothing sent; --pr {asked} is not the reviewed pull request #{known}")
    if not (asked or known):
        sys.exit("no pull request found for the run or the branch; pass --pr N")
    owner, name = reviewed_repo.split("/") if reviewed_repo else gh_api.repo_owner_name(repo)
    return owner, name, asked or known


def compared(ctx, base, head, field, repo):
    return gh_api.gh(["api", f"repos/{ctx['owner']}/{ctx['name']}/compare/{base}...{head}", "--jq", f".{field}"], repo).strip()


def merge_base(ctx, reviewed, repo):
    return compared(ctx, ctx["base"], reviewed, "merge_base_commit.sha", repo)


def fetch_pr(repo, run, pr, reviewed):
    owner, name, pr = reviewed_pr(repo, run, pr)
    ctx = {"owner": owner, "name": name, "pr": pr, "pending": None, "viewer": gh_api.viewer_login(repo)}
    base = pulls_path(ctx)
    view = json.loads(gh_api.gh(["pr", "view", str(pr), "--repo", f"{owner}/{name}", "--json", "headRefOid,baseRefOid"], repo))
    ctx["head"], ctx["base"] = view["headRefOid"], view["baseRefOid"]
    ctx["merge_base"] = merge_base(ctx, reviewed, repo)
    ctx["files"] = [changed_file["filename"] for changed_file in gh_api.rest_list(f"{base}/files", repo)]
    reviews = gh_api.rest_list(f"{base}/reviews", repo)
    ctx["review_ids"] = {str(review["id"]) for review in reviews}
    ctx["comments"] = gh_api.rest_list(f"{base}/comments", repo)
    pending = next((review for review in reviews if review["state"] == "PENDING"), None)
    if pending:
        comments = gh_api.rest_list(f"{base}/reviews/{pending['id']}/comments", repo)
        ctx["pending"] = {
            "id": pending["id"],
            "node_id": pending["node_id"],
            "commit_id": pending["commit_id"],
            "html_url": pending.get("html_url", ""),
            "body": pending.get("body") or "",
            "comments": {comment["id"]: comment["node_id"] for comment in comments},
        }
        ctx["comments"] = [*ctx["comments"], *comments]
    ctx["comment_ids"] = {str(comment["id"]) for comment in ctx["comments"]}
    return ctx


def current_review(ctx):
    return str(ctx["pending"]["id"]) if ctx["pending"] else Ref("review", "id")


def pending_line(ctx, reviewed, verb):
    pending = ctx["pending"]
    if not pending:
        return f"pending review: none; {verb} creates one on {reviewed[:9]}"
    if rf.same_commit(pending["commit_id"], reviewed):
        return f"pending review: {pending['id']} on {reviewed[:9]} exists; {verb} adds to it"
    return f"pending review: {pending['id']} exists on {pending['commit_id'][:9]}, another commit than the reviewed {reviewed[:9]}; {verb} adds to it anyway"


def indent(text):
    return "\n".join("    " + line if line else "" for line in text.split("\n"))


def warning_lines(warnings):
    return [f"  warning: {warning}" for warning in warnings]


def screened(label, text, ctx):
    problem, warnings = screen(text, ctx)
    if problem:
        sys.exit(f"nothing sent; the {label}: {problem}")
    print_warnings(f"{label}:", warnings)
    return warnings


def checked(label, body, ctx):
    screened(label, body, ctx)
    return body


def checked_body(run, ctx, rows, review_id):
    return checked("review body", review_body(run, rows, review_id, ctx["kept"]), ctx)


def pending_comment_label(comment, rows, finding_of):
    mid = next((candidate for candidate, row in rows.items() if row.get("comment_id") == str(comment["id"])), None)
    return f"comment of {rf.numbered(mid, finding_of)}" if mid else f"draft of yours on {draft_place(comment)}"


def pending_warnings(run, ctx, rows, body):
    finding_of = rf.read_numbers(run)
    found = screened("review body", body, ctx)
    return found + [
        warning for comment in in_pending_review(ctx) for warning in screened(pending_comment_label(comment, rows, finding_of), comment.get("body") or "", ctx)
    ]


def body_lines(label, body, ctx):
    problem, warnings = screen(body, ctx)
    return [f"{label}:", indent(body)] + ([f"  cannot post: {problem}"] if problem else []) + warning_lines(warnings)


def updates_what(item):
    if item["submitted"]:
        return f"the {submitted_label(item['submitted'])}"
    return f"its published comment {item['row'].get('url', '')}" if item["published"] else "the comment"


def update_line(item):
    if item["published"]:
        return f"  changed since posting: --update-published {item['label']} updates {updates_what(item)}"
    return f"  changed since posting: --post updates {updates_what(item)}"


def anchor_place(anchor):
    if anchor["kind"] == "body":
        return "review body"
    return anchor["path"] + (f":{rf.line_span(anchor['line'], anchor['end_line'])}" if anchor["line"] else "")


def item_lines(item):
    out = [f"{item['label']}: {item['title']}"]
    if item["action"] == "covered":
        return out + [f"  covered by {item['lead']}"] + ([f"  cannot post: {item['problem']}"] if item["problem"] else [])
    anchor = item["anchor"]
    if anchor:
        out.append(f"  anchor: {anchor_place(anchor)} ({anchor['kind']})")
    if item["gone"]:
        out.append(f"  {item['gone']}")
    if item["fallback"]:
        out.append(f"  {item['fallback']}")
    if item["moved"]:
        out.append("  the code moved since its text was drafted")
    if item["downgraded"]:
        out.append("  suggestion sent as a plain code block")
    if item["action"] == "skip":
        return out + [f"  already posted: {item['row'].get('url', '')}"]
    if item["action"] == "adopt":
        return out + [f"  already on GitHub, though this run has no record of it: {item['existing'].get('html_url', '')}; --post records it"]
    if item["action"] == "update":
        out.append(update_line(item))
    if item["problem"]:
        return out + [f"  cannot post: {item['problem']}"]
    return out + ["  text:", indent(item["text"])] + warning_lines(item["warnings"])


def published_items(items):
    return [item for item in items if item["published"]]


def findings_of(items):
    return ",".join(item["label"] for item in items)


def published_lines(run, ctx, held):
    if not held:
        return []
    out = ["published; changes on GitHub at once:", *(line for item in held for line in item_lines(item))]
    rows = rf.read_posted(run)
    for rid in submitted_ids(held):
        out += body_lines(submitted_label(rid), submitted_body(run, rows, rid), ctx)
    return out + [f"  --post leaves these as they are; --update-published {findings_of(held)} sends them, once you type the pull request number at a terminal"]


def preview(run, ctx, items, reviewed):
    staged, held = [item for item in items if not item["published"]], published_items(items)
    out = [f"pull request: {ctx['owner']}/{ctx['name']}#{ctx['pr']}", *(line for item in staged for line in item_lines(item))]
    review_id = current_review(ctx)
    sending = [item for item in staged if item["action"] in RECORDS and not item["problem"]]
    rows = planned_rows(rf.read_posted(run), sending, review_id, "")
    out += body_lines("review body", review_body(run, rows, review_id, ctx["kept"]), ctx)
    if ctx["kept"]:
        out.append(f"  keeps the text already in pending review {ctx['pending']['id']} on GitHub, with this run's text below it")
    out += published_lines(run, ctx, held)
    if not rf.same_commit(ctx["head"], reviewed):
        out.append(f"head moved: the pull request head is {ctx['head'][:9]}, the review judged {reviewed[:9]}; comments anchor on the reviewed commit")
    out.append(pending_line(ctx, reviewed, "--post"))
    out += own_draft_lines(own_drafts(ctx, rows))
    print("\n".join(out))


def posted_where(item, posted):
    if item["submitted"]:
        return f"in the {submitted_label(item['submitted'])}"
    return "in the review body" if item["anchor"]["kind"] == "body" else f"comment {posted.get('comment_id', '')} {posted.get('url', '')}"


def posted_lines(sending, results):
    review = results.get("review")
    out = [f"  review {review['id']} {review.get('html_url', '')}"] if review else []
    return out + [f"  {item['label']}: {posted_where(item, results.get(result_key(item['id'])) or item['row'])}" for item in sending]


def posted_summary(items, sending, adopted, held, results, sent_body):
    new, review = sum(item["action"] == "new" for item in sending), results["review"]["id"] if sent_body else ""
    parts = (
        [f"posted {new} comments and updated {len(sending) - new} on review {review}"]
        if sending
        else [f"sent the review body to review {review}"]
        if sent_body
        else []
    )
    parts += [f"recorded {len(adopted)} already on GitHub"] if adopted else []
    return "; ".join(parts + [f"skipped {sum(item['action'] == 'skip' for item in items)} already posted"])


def held_line(held):
    return (
        f"not sent: {', '.join(item['label'] for item in held)} changed since posting, and GitHub already shows the comment; "
        f"--update-published {findings_of(held)} sends the change once you type the pull request number at a terminal"
    )


def record_sent(run, rows, results, sending, kept=None):
    try:
        if kept:
            rf.write_text(*kept)
        rf.write_posted(run, {mid: {k: str(resolve_refs(v, results)) for k, v in row.items()} for mid, row in rows.items()})
    except BaseException:
        print("\n".join(["posted.tsv was not updated; this batch is on GitHub:", *posted_lines(sending, results)]), file=sys.stderr)
        raise


def today():
    return datetime.date.today().isoformat()


def post(args, ctx, items, reviewed):
    held = published_items(items)
    sending = [item for item in items if item["action"] in SENDS and not item["published"]]
    adopted = [item for item in items if item["action"] == "adopt"]
    refuse_blocked(sending + [item for item in items if item["action"] == "covered"])
    if held:
        print(held_line(held), file=sys.stderr)
    review_id = current_review(ctx)
    rows = planned_rows(rf.read_posted(args.run), sending + adopted, review_id, today())
    sends_body = bool(sending) or not holds_our_body(args.run, ctx, rows)
    if not (sends_body or adopted):
        print("nothing to post: the review body and every Post-marked finding are already posted", file=sys.stderr)
        return
    calls = post_calls(ctx, sending, checked_body(args.run, ctx, rows, review_id), reviewed) if sends_body else []
    if sends_body:
        print(pending_line(ctx, reviewed, "this batch"), file=sys.stderr)
    if args.dry_run:
        write_payload(args.run, calls)
        return
    results = execute(calls, args.repo, ctx, items)
    if ctx["pending"]:
        results["review"] = ctx["pending"]
    kept = sends_body and (rf.kept_body_path(args.run, results["review"]["id"]), ctx["kept"] + "\n")
    record_sent(args.run, rows, results, sending, kept)
    print(posted_summary(items, sending, adopted, held, results, sends_body), file=sys.stderr)


def unpicked_siblings(held, picked):
    return {rid: [item for item in held if item["submitted"] == rid and item not in picked] for rid in submitted_ids(picked)}


def refuse_split_bodies(held, picked):
    split = [
        f"the {submitted_label(rid)} also holds the changed text of {', '.join(item['label'] for item in rest)}; name it too"
        for rid, rest in unpicked_siblings(held, picked).items()
        if rest
    ]
    if split:
        sys.exit("nothing sent; " + "; ".join(split))


def picked_published(run, spec, held):
    finding_of, by_id = rf.read_numbers(run), {item["id"]: item for item in held}
    picked = picked_ids(spec, finding_of, "--update-published", run)
    refused = [rf.numbered(mid, finding_of) for mid in picked if mid not in by_id]
    if refused:
        sys.exit("nothing sent; not a published comment changed since posting: " + ", ".join(refused))
    return [item for item in held if item["id"] in picked]


def update_published(args, ctx, items):
    held = published_items(items)
    picked = picked_published(args.run, args.update_published, held)
    refuse_blocked(picked)
    refuse_split_bodies(held, picked)
    rows = planned_rows(rf.read_posted(args.run), picked, "", today())
    calls = published_calls(args.run, ctx, picked, rows)
    if args.dry_run:
        write_payload(args.run, calls)
        return
    confirm(args, ctx, f"change {plural(len(picked), 'published comment')} on GitHub now", ["--update-published", args.update_published])
    results = execute(calls, args.repo, ctx, items)
    record_sent(args.run, rows, results, picked)
    print("\n".join(["updated on GitHub:", *posted_lines(picked, results)]), file=sys.stderr)


def ask_terminal(prompt):
    with open("/dev/tty", "rb+", buffering=0) as tty:
        tty.write(prompt.encode())
        return tty.readline().decode()


def own_command(args, action):
    pr_args = ["--pr", str(args.pr)] if args.pr else []
    return shlex.join(["python3", os.path.abspath(__file__), os.path.abspath(args.run), "--repo", os.path.abspath(args.repo), *pr_args, *action])


def confirm(args, ctx, what, action):
    if args.confirm is not None:
        return confirmed_by_flag(args, ctx)
    try:
        typed = ask_terminal(f"Type the pull request number ({ctx['pr']}) to {what}: ").strip()
    except OSError:
        sys.exit(
            f"nothing sent; to {what}, confirm with --confirm {ctx['pr']} once the user has said yes to it, "
            f"or run this at a terminal:\n! {own_command(args, action)}"
        )
    if typed != str(ctx["pr"]):
        sys.exit(f"nothing sent; you typed {typed!r}, not the pull request number {ctx['pr']}")


def confirmed_by_flag(args, ctx):
    if args.confirm != ctx["pr"]:
        sys.exit(f"nothing sent; --confirm {args.confirm} is not the pull request number {ctx['pr']}")


def submit_confirmation(verdict, drafts, warned):
    if not (drafts or warned or verdict in CONFIRMED_VERDICTS):
        return None
    also = f", publishing {plural(len(drafts), 'draft')} of your own with it" if drafts else ""
    return CONFIRMED_VERDICTS.get(verdict, "submit as comment") + also + (", despite the warnings above" if warned else "")


def submit(args, ctx, verdict):
    pending = ctx["pending"]
    if not pending:
        sys.exit("no pending review on the pull request; run --post first")
    rows = rf.read_posted(args.run)
    if str(pending["id"]) not in rf.own_reviews(args.run, rows):
        sys.exit(f"nothing sent; pending review {pending['id']} holds nothing this run posted; run --post first, or submit it on GitHub")
    body = review_body(args.run, rows, pending["id"], ctx["kept"])
    warned = pending_warnings(args.run, ctx, rows, body)
    drafts = own_drafts(ctx, rows)
    if drafts:
        print("\n".join(own_draft_lines(drafts)), file=sys.stderr)
    calls = [{"method": "POST", "path": f"{pulls_path(ctx)}/reviews/{pending['id']}/events", "fields": {"event": VERDICTS[verdict], "body": body}}]
    if args.dry_run:
        write_payload(args.run, calls)
        return
    what = submit_confirmation(verdict, drafts, warned)
    if what:
        confirm(args, ctx, what, ["--submit", verdict])
    execute(calls, args.repo, ctx)
    rf.record_submitted(args.run, pending["id"])
    print(f"submitted review {pending['id']} as {verdict}", file=sys.stderr)


def close_text(run, mid, shas):
    own = rf.read_text(rf.close_text_path(run, mid))
    if own:
        return own
    return f"Looks fixed in {shas[0][:7]}." if shas else "Looks fixed."


NO_FIX_COMMIT = "no fix commit to check against the pull request"
ON_HEAD = ("ahead", "identical")


def off_head(ctx, sha, repo):
    where = f"the pull request's head {ctx['head'][:7]}"
    try:
        on_head = compared(ctx, sha, ctx["head"], "status", repo) in ON_HEAD
    except gh_api.GhError as err:
        return f"GitHub cannot compare its fix {sha[:7]} with {where}, so the fix may not be pushed ({err})"
    return None if on_head else f"its fix {sha[:7]} is not on {where}; close it once the fix is on the pull request"


UNFETCHED_NEXT = "fetch {it} if {one}, or reword the status or keep the thread open with --keep-open"


def unfetched(tokens):
    if not tokens:
        return None
    if len(tokens) == 1:
        return f"its status names {tokens[0]}, which is not a commit in this clone; {UNFETCHED_NEXT.format(it='it', one='it is one')}"
    names = joined(tokens)
    return f"its status names {names}, which are not commits in this clone; {UNFETCHED_NEXT.format(it='them', one='they are')}"


def fix_check(ctx, shas, unknown, repo):
    if unknown:
        return unfetched(unknown), []
    if not shas:
        return None, [NO_FIX_COMMIT]
    return next(filter(None, (off_head(ctx, sha, repo) for sha in shas)), None), []


def since_others(replies, viewer):
    start = max((i + 1 for i, (author, _) in enumerate(replies) if author != viewer), default=0)
    return replies[start:]


def already_replied(thread, text, viewer):
    return pc.short_reply(viewer, text) in since_others(thread["replies"], viewer)


def close_items(run, ctx, repo, viewer):
    finding_of, found, titles, closable, items = rf.read_numbers(run), findings(run), rf.report_titles(run), rf.closable(run), []
    for mid in rf.in_number_order(closable, finding_of):
        candidate = closable[mid]
        shas = rf.commits_named(repo, candidate.status["ref"])
        text = unwrap(close_text(run, mid, shas))
        replied = already_replied(candidate.thread, text, viewer)
        off, fix_warnings = fix_check(ctx, shas, rf.commits_unknown(repo, candidate.status["ref"]), repo)
        problem, warnings = (None, []) if replied else screen(text, ctx)
        items.append(
            {
                **item_head(mid, finding_of, found, titles),
                "ref": candidate.status["ref"],
                "url": candidate.posted["url"],
                "thread": candidate.thread,
                "text": text,
                "replied": replied,
                "problem": off or problem,
                "warnings": fix_warnings + warnings,
            }
        )
    return items


def can_resolve(item):
    return item["thread"]["can_resolve"] == "1"


def last_reply(replies, viewer):
    return next((rf.reply_line(author, text) for author, text in reversed(replies) if author != viewer), "none")


def pending_refusal(ctx):
    pending = ctx["pending"]
    return pending and (
        f"you have pending review {pending['id']} on the pull request; submit or delete your pending review first, "
        "since a reply held in it would be invisible to the author"
    )


def replied_then(item):
    return "--close only resolves the thread" if can_resolve(item) else "you cannot resolve the thread, so --close keeps it open and no longer offers it"


def list_closable(ctx, items, viewer):
    out = [f"pull request: {ctx['owner']}/{ctx['name']}#{ctx['pr']}"]
    for item in items:
        out += [
            f"{item['label']}: {item['title']}",
            f"  fixed in: {item['ref'] or '(no ref)'}",
            f"  thread: {item['url']}",
            f"  last reply: {last_reply(item['thread']['replies'], viewer)}",
            "  can resolve: " + ("yes" if can_resolve(item) else "no; the reply is sent and the thread left open"),
        ]
        reply = [f"  reply: already sent; {replied_then(item)}"] if item["replied"] else ["  reply:", indent(item["text"])]
        out += ([f"  cannot send: {item['problem']}"] if item["problem"] else []) + reply + warning_lines(item["warnings"])
    if not items:
        out.append("nothing to close: no posted finding is marked fixed with its thread still open")
    refused = pending_refusal(ctx)
    if refused and items:
        out.append(f"cannot close: {refused}")
    print("\n".join(out))


SETTLED = {"resolved": "its thread is already resolved on GitHub", "missing": "its comment is no longer on the pull request"}


def settled_threads(run, mids):
    threads = rf.posted_threads(run, rf.read_posted(run))
    return {mid: SETTLED[threads[mid]["state"]] for mid in mids if threads.get(mid, {}).get("state") in SETTLED}


def picked_ids(spec, finding_of, flag, run):
    texts = rf.finding_texts(re.sub(r"\s*,\s*", ",", spec.strip()).rstrip(","))
    if not texts:
        sys.exit(f"bad {flag} {spec!r}; use {flag} <finding>[,<finding>]")
    return rf.in_number_order(dict.fromkeys(rf.finding_id(text, finding_of, run) for text in texts), finding_of)


def chosen(run, spec, items):
    finding_of, by_id = rf.read_numbers(run), {item["id"]: item for item in items}
    picked = picked_ids(spec, finding_of, "--close", run)
    settled = settled_threads(run, [mid for mid in picked if mid not in by_id])
    refused = [rf.numbered(mid, finding_of) for mid in picked if mid not in by_id and mid not in settled]
    if refused:
        sys.exit("nothing sent; not closable (a thread you posted, still open, marked fixed, not kept open): " + ", ".join(refused))
    refuse_blocked([by_id[mid] for mid in picked if mid in by_id])
    for mid in settled:
        print(f"{rf.numbered(mid, finding_of)}: {settled[mid]}; skipped", file=sys.stderr)
    return [item for item in items if item["id"] in picked]


def close_calls(item):
    tid = item["thread"]["thread_id"]
    calls = (
        []
        if item["replied"]
        else [
            {
                "graphql": "addPullRequestReviewThreadReply",
                "finding": item["id"],
                "as": "reply",
                "variables": {"pullRequestReviewThreadId": tid, "body": item["text"]},
            }
        ]
    )
    if can_resolve(item):
        calls.append({"graphql": "resolveReviewThread", "variables": {"threadId": tid}, "finding": item["id"], "as": "resolve"})
    return calls


def resolved(results):
    return results.get("resolve", {}).get("resolved")


def closed_row(item, row, results, today):
    if not results:
        return row
    reply = results.get("reply")
    return {
        **row,
        "state": "resolved" if resolved(results) else row["state"],
        "date": today,
        "replies": pc.add_reply(row["replies"], reply["login"], item["text"]) if reply else row["replies"],
    }


def reply_word(item, results):
    return "replied" if results.get("reply") else "already replied" if item["replied"] else None


def close_outcome(item, results):
    said_so = reply_word(item, results)
    if not said_so:
        return "nothing sent"
    if resolved(results):
        return f"{said_so} and resolved"
    return f"{said_so}; " + ("not resolved" if can_resolve(item) else "left open, you cannot resolve it; no longer offered for closing")


def in_flight(item, results, err):
    rejected, said_so = isinstance(err, gh_api.GhError), reply_word(item, results)
    if not said_so:
        return "nothing sent" if rejected else "its reply may be on GitHub"
    return f"{said_so}; " + ("not resolved" if rejected else "it may be resolved")


def stopped_at(item, results, err, done):
    return (
        f"the close stopped at {item['label']}: {in_flight(item, results, err)}; done before it: "
        + ("; ".join(done) or "none")
        + "; pr/threads.tsv holds what was done"
    )


def close_threads(run, items, repo):
    rows, done, today = rf.read_threads(run), [], datetime.date.today().isoformat()
    for item in items:
        results = {}
        try:
            for call in close_calls(item):
                results[call["as"]] = send(call, results, repo)
        except BaseException as err:
            message = stopped_at(item, results, err, done)
            if isinstance(err, (gh_api.GhError, UnexpectedReply)):
                sys.exit(f"{err}\n{message}")
            print(message, file=sys.stderr)
            raise
        finally:
            rows[item["id"]] = closed_row(item, rows[item["id"]], results, today)
            rf.write_threads(run, rows)
        if not can_resolve(item):
            record_kept(run, item["id"], CANNOT_RESOLVE)
        done.append(f"{item['label']}: {close_outcome(item, results)}")
    print("\n".join(["closed:", *(f"  {outcome}" for outcome in done)]), file=sys.stderr)


def refresh_threads(run, ctx, repo):
    pull = pc.fetch(ctx["owner"], ctx["name"], ctx["pr"], repo)
    threads = pc.link_threads(run, rf.read_posted(run), pull, datetime.date.today().isoformat())
    if threads.unread:
        sys.exit(
            f"nothing sent; --close reads only the first {pc.THREAD_LIMIT} review threads of a pull request, and this one has "
            f"{threads.unread} more; resolve the posted findings' threads on GitHub by hand"
        )


def close(args, ctx):
    viewer = ctx["viewer"]
    refresh_threads(args.run, ctx, args.repo)
    items = close_items(args.run, ctx, args.repo, viewer)
    if not args.close:
        return list_closable(ctx, items, viewer)
    sending = chosen(args.run, args.close, items)
    if not sending:
        print("nothing sent", file=sys.stderr)
        return
    refused = pending_refusal(ctx)
    if refused:
        sys.exit(f"nothing sent; {refused}")
    for item in sending:
        print_warnings(f"{item['label']}:", item["warnings"])
    calls = [call for item in sending for call in close_calls(item)]
    if args.dry_run:
        write_payload(args.run, calls)
        return
    confirm(args, ctx, f"reply and resolve {plural(len(sending), 'thread')}", ["--close", args.close])
    close_threads(args.run, sending, args.repo)


CANNOT_RESOLVE = "replied that it looks fixed; you cannot resolve the thread"


def record_kept(run, mid, reason):
    kept = rf.read_kept_open(run)
    kept[mid] = {"reason": reason, "date": datetime.date.today().isoformat()}
    rf.write_kept_open(run, kept)


KEEP_SPEC = re.compile(rf"^({rf.FINDING_REF})(?::(.*))?$", re.S)


def keep_open(run, spec):
    match = KEEP_SPEC.match(spec.strip())
    if not match:
        sys.exit(f"bad --keep-open {spec!r}; use <finding>[:<reason>]")
    finding_of = rf.read_numbers(run)
    mid = rf.finding_id(match.group(1), finding_of, run)
    if not rf.has_thread(rf.read_posted(run).get(mid, {})):
        sys.exit(f"{rf.numbered(mid, finding_of)} has no posted thread to keep open")
    record_kept(run, mid, match.group(2) or "")
    print(f"{rf.numbered(mid, finding_of)}: its thread is kept open; it is no longer offered for closing", file=sys.stderr)


GROUP_SPEC = re.compile(rf"^({rf.FINDING_REF}):(.+)$", re.S)


class Grouping(NamedTuple):
    finding_of: dict
    ins: dict
    rows: dict
    groups: dict
    leads: dict
    credits: set


def grouping(run):
    groups = rf.read_groups(run)
    return Grouping(
        finding_of=rf.read_numbers(run),
        ins=rf.read_instructions(run),
        rows=rf.read_posted(run),
        groups=groups,
        leads=rf.members_of(groups),
        credits=rf.credit_ids(rf.read_findings(run)),
    )


def group_problem(grouped, lead, mid):
    covering = rf.lead_of(grouped.groups, mid)
    if grouped.ins.get(mid, {}).get("choice") != "post":
        return "it is not marked Post"
    if mid in grouped.credits:
        return "it is a credit"
    if rf.has_comment(grouped.rows.get(mid, {})):
        return "it already has a comment on GitHub"
    if covering is not None and (mid == lead or covering != lead):
        return f"it is covered by {rf.numbered(covering, grouped.finding_of)}"
    if mid != lead and mid in grouped.leads:
        return "it leads a group of its own"
    return None


def member_problem(grouped, lead, mid):
    return "it is the lead itself" if mid == lead else group_problem(grouped, lead, mid)


def redraft_lead(run, grouped, lead):
    state = grouped.rows.get(lead, {}).get("state")
    if state == "edited":
        print(f"{rf.numbered(lead, grouped.finding_of)}: its text is marked edited and stays, though the group changed under it", file=sys.stderr)
    if state != "drafted":
        return
    rf.write_posted(run, {mid: row for mid, row in grouped.rows.items() if mid != lead})
    if os.path.exists(rf.posted_path(run, lead)):
        os.remove(rf.posted_path(run, lead))
    print(f"{rf.numbered(lead, grouped.finding_of)}: its drafted text is dropped; draft it again with the findings it covers", file=sys.stderr)


def group(run, spec):
    match = GROUP_SPEC.match(spec.strip())
    if not match:
        sys.exit(f"bad --group {spec!r}; use <lead>:<finding>[,<finding>]")
    grouped = grouping(run)
    lead, members = rf.finding_id(match.group(1), grouped.finding_of, run), picked_ids(match.group(2), grouped.finding_of, "--group", run)
    refuse_problems(
        "nothing recorded",
        [
            (rf.numbered(lead, grouped.finding_of), group_problem(grouped, lead, lead)),
            *((rf.numbered(mid, grouped.finding_of), member_problem(grouped, lead, mid)) for mid in members),
        ],
    )
    rf.write_groups(run, {**grouped.groups, **{mid: {"lead": str(lead), "date": today()} for mid in members}})
    for mid in members:
        print(f"{rf.numbered(mid, grouped.finding_of)}: covered by {rf.numbered(lead, grouped.finding_of)}", file=sys.stderr)
    redraft_lead(run, grouped, lead)


def ungroup(run, spec):
    finding_of, groups = rf.read_numbers(run), rf.read_groups(run)
    picked, leads = picked_ids(spec, finding_of, "--ungroup", run), rf.members_of(groups)
    loose = [rf.numbered(mid, finding_of) for mid in picked if mid not in groups and mid not in leads]
    if loose:
        sys.exit("nothing removed; not in a group: " + ", ".join(loose))
    freed = {member: rf.lead_of(groups, member) for mid in picked for member in leads.get(mid, [mid])}
    rf.write_groups(run, {mid: row for mid, row in groups.items() if mid not in freed})
    for mid in rf.in_number_order(freed, finding_of):
        print(f"{rf.numbered(mid, finding_of)}: no longer covered by {rf.numbered(freed[mid], finding_of)}", file=sys.stderr)


DRAFT_HEAD = re.compile(rf"^## ({ids.prose_pattern(ids.F)}): (.+?)\s*$")
DRAFT_FORM = re.compile(r"^(?:comment|question|suggestion)(?:, one general comment|, one per place)?$")
NOT_DRAFTED = re.compile(r"^not drafted: (.+)$")
DRAFT_FENCE = re.compile(r"^(`{4,}|~{4,})\s*$")


def refuse_answer(index, expected):
    sys.exit(f"nothing saved; line {index + 1} of the answer: {expected}")


def skip_blank(lines, index):
    while index < len(lines) and not lines[index].strip():
        index += 1
    return index


def fenced_draft(lines, index):
    fence = DRAFT_FENCE.match(lines[index]) if index < len(lines) else None
    if not fence:
        refuse_answer(index, "a fence of four or more backticks or tildes was expected")
    end = next((i for i in range(index + 1, len(lines)) if rf.closes_fence(lines[i], fence.group(1))), None)
    if end is None:
        refuse_answer(index, "its fence is never closed")
    return end + 1, "\n".join(lines[index + 1 : end])


def answer_parts(text):
    lines, parts, index = text.split("\n"), [], 0
    while (index := skip_blank(lines, index)) < len(lines):
        head = DRAFT_HEAD.match(lines[index])
        if not head:
            refuse_answer(index, "a heading `## <finding>: <form>` was expected")
        finding, said = head.groups()
        missing = NOT_DRAFTED.match(said)
        if missing:
            parts.append((finding, None, missing.group(1)))
            index += 1
            continue
        if not DRAFT_FORM.match(said):
            refuse_answer(index, f"{said!r} is not comment, question, or suggestion")
        start = index
        index, draft = fenced_draft(lines, skip_blank(lines, index + 1))
        if not draft.strip():
            refuse_answer(start, f"the draft of {finding} is empty")
        parts.append((finding, said, draft))
    return parts


def checked_drafts(run, finding_of, parts):
    instructions, groups, seen = rf.read_instructions(run), rf.read_groups(run), set()
    out = []
    for finding, form, text in parts:
        mid = rf.finding_id(finding, finding_of, run)
        if instructions.get(mid, {}).get("choice") != "post":
            sys.exit(f"nothing saved; {rf.numbered(mid, finding_of)} is not marked Post")
        if covered := rf.covered_refusal(groups, mid, finding_of):
            sys.exit(f"nothing saved; {covered}")
        if mid in seen:
            sys.exit(f"nothing saved; {rf.numbered(mid, finding_of)} is answered twice")
        seen.add(mid)
        out.append((mid, form, text))
    return out


def save_drafts(run, answer):
    text = rf.read_text(answer)
    if not text:
        sys.exit(f"nothing saved; no answer in {answer}")
    parts = answer_parts(text)
    finding_of = rf.read_numbers(run)
    for mid, form, said in checked_drafts(run, finding_of, parts):
        if form is None:
            print(f"{rf.numbered(mid, finding_of)}: not drafted: {said}", file=sys.stderr)
            continue
        rf.write_text(rf.draft_path(run, mid), said.strip("\n") + "\n")
        print(f"{rf.numbered(mid, finding_of)}={rf.draft_path(run, mid)}")
        print(f"{rf.numbered(mid, finding_of)}: {form}", file=sys.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Preview, post, and submit a run's Post-marked findings as a pending GitHub review.")
    parser.add_argument("run")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--pr", type=int)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--post", action="store_true", help="send the previewed comments and the review body to the pending review")
    action.add_argument(
        "--submit",
        choices=list(VERDICTS),
        help="submit the pending review with this verdict; approve, request-changes, and comment on a pending review "
        "that holds drafts of your own or text that drew a warning ask you to type the pull request number at a terminal, "
        "or take it as --confirm PR",
    )
    action.add_argument(
        "--close",
        nargs="?",
        const="",
        metavar="<finding>[,<finding>]",
        help="list the posted findings marked fixed whose threads are still open; "
        "with findings, reply and resolve their threads once you type the pull request number at a terminal",
    )
    action.add_argument(
        "--update-published",
        metavar="<finding>[,<finding>]",
        help="send the changed text of these findings' comments that GitHub already shows (in a submitted review) "
        "once you type the pull request number at a terminal; --post never changes them",
    )
    action.add_argument("--keep-open", metavar="<finding>[:<reason>]", help="stop offering the finding's thread for closing")
    action.add_argument(
        "--group",
        metavar="<lead>:<finding>[,<finding>]",
        help="record that the findings are covered by the comment of the lead finding, which is drafted and posted for them all",
    )
    action.add_argument("--ungroup", metavar="<finding>[,<finding>]", help="take these findings out of their groups; naming a lead dissolves its group")
    action.add_argument(
        "--render-body",
        action="store_true",
        help="write how the change was reviewed into posted/review.md below the text already there, replacing what an earlier run wrote",
    )
    action.add_argument(
        "--save-drafts",
        metavar="FILE",
        help="save the post-drafter's answer in FILE as posted/draft-<merged id>.md, one per Post-marked finding, from headings `## <finding>: <form>`; print <finding id>=<path> for each",
    )
    parser.add_argument(
        "--confirm", type=int, metavar="PR", help="the pull request number, given in place of typing it at a terminal, once the user has said yes to this step"
    )
    parser.add_argument("--dry-run", action="store_true", help="write the calls to <run>/posted/payload.json instead of making them")
    args = parser.parse_args(argv)
    if args.dry_run and not (args.post or args.submit or args.close or args.update_published):
        parser.error("--dry-run goes with --post, --submit, --close <finding>, or --update-published <finding>")
    if args.keep_open is not None:
        return keep_open(args.run, args.keep_open)
    if args.group:
        return group(args.run, args.group)
    if args.ungroup:
        return ungroup(args.run, args.ungroup)
    if args.save_drafts:
        return save_drafts(args.run, args.save_drafts)
    if args.render_body:
        return render_body(args.run, args.repo)
    reviewed = reviewed_commit(args.run, args.repo)
    ctx = {**fetch_pr(args.repo, args.run, args.pr, reviewed), "local": local_paths(args.run, args.repo), "known": readable(feature_ids, args.repo)}
    ctx["kept"] = kept_body(args.run, ctx)
    if args.submit:
        return submit(args, ctx, args.submit)
    if args.close is not None:
        return close(args, ctx)
    items = plan_items(args.run, ctx, read_hunks(pr_patch(args.repo, ctx["merge_base"], reviewed)), reviewed, args.repo)
    if args.update_published:
        return update_published(args, ctx, items)
    return post(args, ctx, items, reviewed) if args.post else preview(args.run, ctx, items, reviewed)


if __name__ == "__main__":
    main()
