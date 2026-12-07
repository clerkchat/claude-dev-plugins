#!/usr/bin/env python3
"""Render report.md for a review run from merged.md, the verify files, and the slice map.

Usage: render-report.py RUN_DIR --target T --branch B --base SHA --head SHA
         [--repo PATH] [--routing routing.md] [--threshold 80]
         [--summary summary.md] [--not-reviewed not-reviewed.md] [--out report.md]

Selection: a finding is dropped when its verdict is rejected. Confidence after
verification decides the section: blocker or major at or above the threshold
go to "Fix before merging"; minor at or above the threshold, and anything from
60 up to the threshold, go to "Worth a look" with a caveat; a blocker below 60
that was not rejected goes to "Needs confirmation". A finding whose origin
(the verifier's, else the reviewers') is `existing`, a defect already on the
remote main that the branch did not introduce or worsen, goes to "Already on
main" instead of any of those three, with a separate pull request as the
action. A tech-debt finding (one with a `debt` label: cleanup, simplify, or
refactor) goes to "Cleanup and refactoring" instead, whatever its origin, with
its label as the action. Each card carries a scope line (fix size, origin, follow-up in another
repository) and the glance table a Size column. Findings with no verdict
are not reported and are counted in "About this review". Findings are laid
out in document order (section, then area ranked by its top finding, then
severity and confidence). A finding gets its id, <repo>:<branch>:F-<number>
(:<hub branch>:F-<number> in a -feature run), at the first render that shows
it, with the repository and branch of --repo; numbers.tsv keeps one row per
finding ever shown (finding id, merged id, section), the shown ones in
document order and then the others as hidden, so an id never changes and is
never given to another finding. A render that makes an id on a detached HEAD
exits before it writes anything. The report names a finding by its short id
among the feature's ids.
RUN_DIR/overrides/<merged id>.md may hold replacement fields (title,
what_changed, steps, impact, snippet, fix) in `key: value` form; they overlay
the merged entry so a re-render keeps hand-written text.
Snippets come from `git show HEAD:path` in --repo when a finding names
`snippet: path:start-end` (at most 12 lines). Prose wraps at --wrap columns (default 80; 0 disables); headings, tables,
code, locations, and anchors are never wrapped. Each card carries an HTML
comment anchor with its canonical finding id, merged id, verify file, and raw files.
A finding appended after a fix may carry `surfaced_by: <merged id>`; its card
then says which fix surfaced it. Any appended finding (reconcile/appended.tsv)
that has no instruction or status yet gets `[new]` after its heading.
RUN_DIR/reconcile/ (from reconcile.py, plus prior.tsv and since.tsv written by
the orchestrator) adds a "Since the previous review" block, a "Reopened"
section for findings marked fixed before and found again, a "Previously
declined" section for declined findings whose reason still holds, and a
history line on every card that matches an earlier finding.
RUN_DIR/resolution/<merged id>.md, when present, renders as a "Resolution"
subsection at the end of the card: what was done and how it differed from
the recommendation.
--set <finding>=STATUS[:REF] changes a finding's status and wins over
everything else in that render. A flag names a finding by its whole id, or
typed as a prefix of its number at least four characters long ("F-k3f9",
"k3f9") among the rows of the run's numbers.tsv. A checkbox in report.md counts as a hand edit only when it
differs from the line last rendered for
that finding (rendered-status.tsv), so a report that predates a status change
never reverts it. --routing defaults to the plugin's own routing.md.
RUN_DIR/status.tsv (merged id, status, ref, date) records what was done
about each finding: open, in-progress, fixed, wont-fix, deferred. Each card
shows it as a checkbox line and the glance table as a column; a checkbox
ticked by hand in the existing report.md is imported into status.tsv before
rendering, so hand edits survive. Every commit a --set ref names is also
appended to RUN_DIR/commits.tsv (merged id, commit, status, date), which is
never rewritten, so a fix of two commits keeps both.
Safeguards: each render stamps the report with a generation number and keeps
that render's snapshots under RUN_DIR/.render/<generation>/, so a report
saved from an editor buffer opened before a later render only contributes the
lines actually changed in it. The previous report is kept as report.prev.md. Two ticked instructions use the first and say so on
the card. A "Notes:" line under each checklist holds free text
(RUN_DIR/notes/<merged id>.md) that survives renders; --note <finding>=FILE appends a
paragraph to it without touching the report. "Fix as noted" means: fix it,
following the Notes, which replace the card's recommendation. "Fix as
recommended (a)" (or "(a, c)") picks labeled alternatives of a recommendation;
the pick is stored in the option column of instructions.tsv.
Any `{#<merged id>}` token in the summary, overrides, or finding text is
replaced by that finding's short id. Titles come from the finding's
`title` field, overridden by RUN_DIR/titles.tsv (merged id, tab, title) when
present, else shortened from the claim.
When RUN_DIR is the run `latest` (`latest-feature`) points at, each render
links review.md (review-feature.md) to its report, as link-latest.py does.
"""

import argparse, os, re, shutil, subprocess, sys, textwrap
from collections import namedtuple

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ids
from records import ROUTING, hub, load_script, next_feature_id, next_id, phrase_of, phrases, plural, read_plain_names, report_shortener
from run_files import (
    CLOSED_STATUSES,
    FINDING_REF,
    anchor_merged_id,
    card_anchor,
    covered_refusal,
    numbered as finding_named,
    PROSE,
    closable,
    code_moved,
    credit_ids,
    drafted_for,
    fenced_lines,
    finding_id,
    has_comment,
    joined_replies,
    label_of,
    log_commits,
    open_fence,
    read_appended,
    read_findings,
    lead_of,
    read_groups,
    read_instructions,
    read_kept_open,
    read_numbers,
    read_posted,
    read_reconcile,
    read_slices,
    read_status,
    read_text,
    report_titles,
    reviewed_head,
    posted_path,
    posted_text,
    posted_threads,
    quoted_rest,
    read_approvals,
    stale_text,
    status_of,
    status_row,
    title_of,
    write_instructions,
    write_number_rows,
    write_posted,
    write_status,
    write_text,
    line_span,
)

mf = load_script("merge-findings.py")
links = load_script("link-latest.py")

SEV = {"blocker": 3, "major": 2, "minor": 1}
TITLES = {}
NAMES = {}
STATUS = {}
INSTR = {}
POSTED = {}
HELD_TEXTS = {}
HELD_COMMITS = []
GROUPS = {}
THREADS = {}
APPROVALS = {}
CLOSABLE = {}
KEPT_OPEN = {}
PR_LINKS = {}
RECON = {"label": "", "matches": {}, "prior": {}, "since": {}, "unmatched": []}
RUN = "."
IDNUM = {}
FINDING_IDS = {}
report_id = str
TITLE_BY_ID = {}
CREDITS = set()
FOUND = {}
REVIEWED = ""


def read_verdicts(run):
    verdicts = {}
    vdir = os.path.join(run, "verify")
    if os.path.isdir(vdir):
        for filename in os.listdir(vdir):
            match = re.match(r"^(\d+)\.md$", filename)
            if not match:
                continue
            text = open(os.path.join(vdir, filename), encoding="utf-8").read()
            verdicts[int(match.group(1))] = parse_verdict(text)
    flat = os.path.join(run, "verdicts.txt")
    if os.path.exists(flat):
        for line in open(flat, encoding="utf-8"):
            match = re.match(r"^\s*id:\s*(\d+)\s*\|(.*)$", line)
            if match:
                verdicts.setdefault(int(match.group(1)), parse_verdict(match.group(2)))
    return verdicts


def parse_verdict(text):
    def g(key, default="", stop="|\n"):
        match = re.search(rf"{key}:\s*([^{stop}]+)", text)
        return match.group(1).strip() if match else default

    conf = re.sub(r"\D", "", g("confidence", "0")) or "0"
    return {
        "verdict": g("verdict", "confirmed").lower(),
        "confidence": int(conf),
        "severity": g("severity", "").lower(),
        "note": g("note", "", "\n"),
        "origin": g("origin", "").lower(),
        "fix_size": g("fix_size", "").lower(),
    }


ORIGIN_WORDS = {"new": "New on this branch", "worsened": "Made worse by this branch", "existing": "Already on main: fix in a separate pull request"}
SIZES = ("trivial", "small", "medium", "large")
DEBT_ORIGIN_WORDS = {"new": "In code new on this branch", "worsened": "In code on main this branch extended", "existing": "In code already on main"}
DEBT_WORDS = {"cleanup": "Cleanup", "simplify": "Simplify", "refactor": "Refactor"}


def debt_intro(entries):
    saved = sum(entry.get("_saves", 0) for entry in entries)
    return (
        "Ways to make the code this change touches smaller and easier to change: cleanups within a function, simplifications that keep the behavior in fewer lines, and refactors that change the structure. None of them holds the merge. Each recommendation says whether it fits in this pull request or belongs in its own."
        + (f" Together they would remove about {saved} lines." if saved else "")
    )


def existing_intro(entries):
    return "Defects that are already on the remote main branch: this branch did not introduce them or make them worse, so they do not hold the merge. Each recommendation is a fix in its own pull request. Fix as recommended records the finding as deferred to that pull request; to fix one on this branch anyway, choose Fix as noted."


def credit_intro(entries):
    marked = sum(1 for entry in entries if choice_of(entry["id"]) == "post")
    return (
        f"Things this change does well, worth telling its author: {plural(len(entries), 'credit')}, {marked} marked Post."
        " Post adds one to the review posted on the pull request and Ignore leaves it out; neither changes a status."
    )


def below_intro(entries):
    return "Major findings the bar left out: the reviewers or the verifier were not sure enough that they exist as described, or no verifier checked them. Each may still be real. Nothing here is acted on unless you tick an instruction."


Section = namedtuple("Section", "key heading action count_label intro counted_when_empty", defaults=(True,))
SECTIONS = [
    Section("reopen", "Reopened", "reopened", "reopened", None),
    Section("pr", "Pull request comments", "pull request comment", None, None),
    Section("fix", "Fix before merging", "fix before merging", "fix", None),
    Section("look", "Worth a look", "worth a look", "look", None),
    Section("confirm", "Needs confirmation", "needs confirmation", "confirm", None),
    Section("existing", "Already on main", "separate pull request", "existing", existing_intro),
    Section("debt", "Cleanup and refactoring", "cleanup", "cleanup", debt_intro),
    Section("declined", "Previously declined", "previously declined", "declined", None),
    Section("credit", "Credits", "credit", "credits", credit_intro, False),
    Section("below", "Below the bar", "below the bar", "below", below_intro),
]
ACTIONS = {section.key: section.action for section in SECTIONS}
DEFECT_SECTIONS = ("reopen", "fix", "look", "confirm", "existing")


def section_counts(routed, separator):
    return ", ".join(
        f"{section.count_label}{separator}{len(routed[section.key])}"
        for section in SECTIONS
        if section.count_label and (section.counted_when_empty or routed[section.key])
    )


def action_of(entry, section):
    """The action for a finding in a section, as the glance table words it; a
    tech-debt finding's is its label."""
    return entry["_debt"] if section == "debt" and entry.get("_debt") else ACTIONS[section]


def scope_of(entry, verdict):
    """Origin and fix size, the verifier's when it gave them, else the
    reviewers'; follow-up as the reviewers wrote it."""
    origin = (verdict.get("origin") or "").strip()
    origin = origin if origin in ORIGIN_WORDS else str(entry.get("origin", "")).lower().strip()
    fix_size = (verdict.get("fix_size") or "").strip()
    fix_size = fix_size if fix_size in SIZES else str(entry.get("fix_size", "")).lower().strip()
    follow_up = str(entry.get("follow_up", "")).strip()
    entry["_origin"] = origin if origin in ORIGIN_WORDS else ""
    entry["_size"] = fix_size if fix_size in SIZES else ""
    entry["_follow"] = "" if follow_up.lower() in ("", "none", "n/a") else follow_up
    debt = str(entry.get("debt", "")).lower().strip()
    entry["_debt"] = debt if debt in DEBT_WORDS else ""
    saves_match = re.search(r"\d+", str(entry.get("saves", "")))
    entry["_saves"] = int(saves_match.group()) if saves_match and entry["_debt"] else 0


def scope_line(entry):
    parts = []
    if entry.get("_saves"):
        parts.append(f"Saves ~{entry['_saves']} lines")
    if entry.get("_size"):
        parts.append(f"Fix size: {entry['_size']}")
    if entry.get("_origin"):
        parts.append((DEBT_ORIGIN_WORDS if entry.get("_debt") else ORIGIN_WORDS)[entry["_origin"]])
    if entry.get("_follow"):
        parts.append(f"Follow-up in {entry['_follow']}")
    return code_spans(" · ".join(parts)) if parts else ""


def size_cell(entry):
    return ", ".join(part for part in (entry.get("_size", ""), "cross-repo" if entry.get("_follow") else "") if part)


def unquote(text):
    text = (text or "").strip()
    while len(text) > 1 and text[0] in "\"'“" and text[-1] in "\"'”.":
        text = text.rstrip(".").strip()
        if text[0] in "\"'“" and text[-1] in "\"'”":
            text = text[1:-1].strip()
        else:
            break
    return text


def snippet(repo, head, spec):
    match = re.match(r"^\s*([^:\s]+):(\d+)(?:-(\d+))?\s*$", spec or "")
    if not match:
        return ""
    path, first_line = match.group(1), int(match.group(2))
    last_line = int(match.group(3) or first_line)
    last_line = min(last_line, first_line + 11)
    try:
        src = subprocess.run(["git", "-C", repo, "show", f"{head}:{path}"], capture_output=True, text=True, check=True).stdout.splitlines()
    except Exception:
        return ""
    lines = src[first_line - 1 : last_line]
    if not lines:
        return ""
    lines = textwrap.dedent("\n".join(lines)).splitlines()
    ext = os.path.splitext(path)[1].lstrip(".") or "text"
    body = "\n".join(lines)
    fence = fence_around(body, 3)
    return f"{fence}{ext}\n// {path}:{first_line}\n" + body + f"\n{fence}"


def area_of(entry, slices):
    slice_names = sorted(name for name in entry["slices"] if name not in ("whole", "all"))
    return label_of(slices, slice_names[0]) if slice_names else "Whole change"


def steps_md(text):
    items = [line.strip() for line in text.split("\n") if line.strip()]
    if len(items) <= 1:
        return text.strip()
    out = []
    for i, item in enumerate(items, 1):
        item = re.sub(r"^(\d+[.)]|-)\s+", "", item)
        out.append(f"{i}. {item}")
    return "\n".join(out)


_LEN = {}


def file_len(repo, head, path):
    if path not in _LEN:
        try:
            out = subprocess.run(["git", "-C", repo, "show", f"{head}:{path}"], capture_output=True, text=True, check=True).stdout
            _LEN[path] = out.count("\n") + (0 if out.endswith("\n") or not out else 1)
        except Exception:
            _LEN[path] = None
    return _LEN[path]


def code_spans(text):
    """Protect identifiers that Markdown would read as emphasis. Wraps bare
    __dunder__ and snake_case tokens that are not already in code spans."""
    parts = re.split(r"(`[^`]*`)", text)
    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r"(?<![`\w])(__[A-Za-z]\w*__)(?![`\w])", r"`\1`", parts[i])
        parts[i] = re.sub(r"(?<![`\w])('_'|\"_\"|_)(?![`\w])", r"`\1`", parts[i])
    return "".join(parts)


def paragraphs(text):
    return [code_spans(paragraph.strip()) for paragraph in re.split(r"\n\s*\n", text) if paragraph.strip()]


def prose(text):
    return sum(([paragraph, ""] for paragraph in paragraphs(text)), [])


def prose_block(heading, text):
    return [f"##### {heading}", ""] + prose(text)


def note_block(heading, note):
    return [f"##### {heading}", "", code_spans(note), ""]


def recommendation(entry):
    return prose_block("Recommendation", entry["fix"]) if entry.get("fix") and entry["fix"].lower() != "none obvious" else []


def instruction_tail(entry):
    out = ["##### Instruction", ""] + instruction_block(INSTR.get(entry["id"]), choices_for(entry["id"]))
    return out + (posted_block(entry["id"]) if choice_of(entry["id"]) == "post" or has_posted_comment(entry["id"]) else [])


def resolution_lines(entry):
    body = read_text(os.path.join(RUN, "resolution", f"{entry['id']}.md"))
    return prose_block("Resolution", body) if body else []


def with_fences_closed(lines):
    fence = open_fence("\n".join(lines).split("\n"))
    return lines + [fence, ""] if fence else lines


def card_text(entry, body):
    return "\n".join(with_fences_closed(body) + instruction_tail(entry))


def claim_lines(entry):
    if entry.get("claim") and title_of(entry, TITLES) != unquote(entry["claim"]).rstrip("."):
        return [code_spans(unquote(entry["claim"]).rstrip(".") + "."), ""]
    return []


NOT_IN_REPORT = "a finding not in this report"


def report_name(mid):
    return report_id(FINDING_IDS[mid]) if mid in FINDING_IDS else NOT_IN_REPORT


def credit_body(entry, verdict, repo, head):
    out = [f"Overlaps {report_name(entry['_overlaps'])}.", ""] if entry.get("_overlaps") in IDNUM else []
    out += claim_lines(entry) + context_lines(entry) + snippet_lines(entry, repo, head)
    if verdict.get("note"):
        out += note_block("Second opinion", verdict["note"])
    return out


_APPENDED = None


def is_new(mid):
    """Added to the run after its first report (a fix's recheck, an
    incremental review, a final pass; listed in reconcile/appended.tsv) and
    not yet acted on. Its heading carries [new] until it gets an
    instruction or a status, so `grep -n '\\[new\\]' report.md` lists what is
    left to look at."""
    global _APPENDED
    if _APPENDED is None:
        _APPENDED = read_appended(RUN)
    return mid in _APPENDED and not decided(mid)


def card(finding, entry, verdict, slices, names, repo, head, section):
    action = action_of(entry, section)
    action = action[:1].upper() + action[1:]
    raw = "pull request" if is_pr(entry) else ", ".join(sorted(set(entry.get("sources", []))))
    if is_pr(entry):
        head_lines = [f"**{action}** · by @{entry.get('author', 'someone')}", ""]
    else:
        focus = phrases(names, sorted(entry["lenses"]))
        head_lines = [f"**{action}** · {area_of(entry, slices)}", "", f"Focus: {focus}", ""]
    status = [] if is_credit(entry) else [status_line(status_row(STATUS, entry["id"])), ""]
    out = (
        [f"#### {report_id(finding)}. {title_of(entry, TITLES)}" + (" [new]" if is_new(entry["id"]) else ""), "", card_anchor(finding, entry["id"], raw), ""]
        + head_lines
        + status
    )
    scope = "" if is_pr(entry) or is_credit(entry) else scope_line(entry)
    if scope:
        out += [scope, ""]
    loc = f"{entry['file']}:{entry['line']}" if entry["line"] else entry["file"]
    file_length = file_len(repo, head, entry["file"]) if entry["line"] else None
    out += [loc, ""]
    history = history_line(entry)
    if history:
        out += [code_spans(history), ""]
    rel = re.sub(r"\D", "", str(entry.get("related_to", "")))
    if rel and int(rel) in IDNUM:
        status_info = status_row(STATUS, int(rel))
        how = f", marked fixed in {status_info['ref']}" if status_info["status"] == "fixed" and status_info.get("ref") else ""
        out += [f"Related to {report_name(int(rel))}{how}; this is a separate issue.", ""]
    if section == "below":
        if verdict.get("verdict") == "unverified":
            why = "Below the bar: no verifier checked it."
        else:
            doubt = (entry.get("uncertainty") or verdict.get("note") or "").split(". ")[0].rstrip(".")
            why = "Below the bar: the verifier had doubts" + (f": {doubt}." if doubt else ".")
        out += [code_spans(why), ""]
    if not is_pr(entry) and PR_LINKS.get(entry["id"]):
        out += [
            "Also raised on the pull request by " + ", ".join(sorted({"@" + comment.get("author", "someone") for comment in PR_LINKS[entry["id"]]})) + ".",
            "",
        ]
    surfaced_by = re.sub(r"\D", "", str(entry.get("surfaced_by", "")))
    if surfaced_by:
        out += [f"Surfaced by the fix for {report_name(int(surfaced_by))}." if int(surfaced_by) in IDNUM else "Surfaced by a fix.", ""]
    if file_length and entry["line"] > file_length:
        out += [f"Line number uncertain: the file has {file_length} lines. The reviewer's evidence in merged.md names the real locations.", ""]
    if is_credit(entry):
        return card_text(entry, out + credit_body(entry, verdict, repo, head))
    if is_pr(entry):
        out += pr_block(entry, "Comment", with_location=False)
        out += _sections(entry, repo, head) + recommendation(entry)
        if verdict.get("note"):
            out += note_block("Second opinion", verdict["note"])
        return card_text(entry, out + resolution_lines(entry))
    out += claim_lines(entry)
    for comment in PR_LINKS.get(entry["id"], []):
        out += pr_block(comment, "Raised on the pull request")
    out += _sections(entry, repo, head)
    if section == "confirm":
        out += note_block("What would confirm it", verdict.get("note") or "Trace the deploy mechanics the reviewer could not see.")
    else:
        out += recommendation(entry)
        if verdict["verdict"] in ("adjusted", "rejected") and verdict.get("note"):
            out += note_block("Second opinion", verdict["note"])
    return card_text(entry, out + resolution_lines(entry))


def _sections(entry, repo, head):
    """Context, How it goes wrong, the snippet, and Why it matters. A pull
    request comment has them only when its verifier filled them in through
    overrides/<merged id>.md; the comment's own words are never rewritten."""
    out = context_lines(entry)
    how = entry.get("steps") or entry.get("scenario", "")
    if how:
        out += ["##### How it goes wrong", ""]
        if entry.get("steps") and "\n" in entry["steps"]:
            out += [code_spans(steps_md(how)), ""]
        else:
            out += prose(how)
    out += snippet_lines(entry, repo, head)
    if entry.get("impact"):
        out += prose_block("Why it matters", entry["impact"])
        if entry.get("uncertainty"):
            out += [code_spans("Uncertain: " + entry["uncertainty"].strip()), ""]
    return out


def context_lines(entry):
    ctx = entry.get("context") or entry.get("what_changed")
    return prose_block("Context", ctx) if ctx else []


def snippet_lines(entry, repo, head):
    snippet_text = snippet(repo, head, entry.get("snippet", ""))
    return [snippet_text, ""] if snippet_text else []


STATUS_WORDS = {"open": "Open", "in-progress": "In progress", "fixed": "Fixed", "wont-fix": "Won't fix", "deferred": "Deferred"}

GEN_RE = re.compile(r"^<!-- review generation (\d+)")
CHECKBOX_RE = re.compile(r"^- \[( |x|X)\] (.*)$")


def card_segments(lines):
    segments = []
    for line, kind in fenced_lines(lines):
        mid = anchor_merged_id(line) if kind == PROSE else None
        if mid is not None:
            segments.append((mid, []))
        elif segments:
            segments[-1][1].append((line, kind))
    return segments


def card_blocks(lines):
    cards = {}
    for mid, body in card_segments(lines):
        block, live = cards.setdefault(mid, {}).setdefault("", []), True
        for line, kind in body:
            if kind == PROSE and (line.startswith("#") or line == "---"):
                if line.startswith(("#### ", "### ", "## ", "# ")):
                    live = False
                heading = line.strip()[len("##### ") :] if line.startswith("##### ") else None
                block = cards[mid].setdefault(heading, []) if live and heading is not None else None
                continue
            if block is not None:
                block.append(line)
    return cards


def warn_open_fence(lines, cards, finding_of):
    if not open_fence(lines):
        return
    last = list(cards)[-1] if cards else None
    where = f"from {finding_named(last, finding_of)} on" if cards else "above the findings"
    print(f"warning: report.md leaves a fence open {where}; no edit below where it opens was read", file=sys.stderr)


def read_card_blocks(run, finding_of):
    path = os.path.join(run, "report.md")
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        lines = f.read().split("\n")
    cards = card_blocks(lines)
    warn_open_fence(lines, cards, finding_of)
    return cards


def status_box(head):
    return next((line for line in head if CHECKBOX_RE.match(line)), None)


def report_generation(run):
    """The generation stamp in the existing report.md: which render produced it."""
    path = os.path.join(run, "report.md")
    if not os.path.exists(path):
        return None
    for i, line in enumerate(open(path, encoding="utf-8")):
        match = GEN_RE.match(line)
        if match:
            return int(match.group(1))
        if i > 40:
            break
    return None


def snapshot_path(run, name):
    """The snapshot written by the render that produced the report as it is on
    disk. A report saved from an editor buffer opened before a later render is
    compared against what that earlier render wrote, so only the lines the
    user changed count as edits."""
    generation = report_generation(run)
    if generation is not None:
        path = os.path.join(run, ".render", str(generation), name)
        if os.path.exists(path):
            return path
    return os.path.join(run, name)


def read_snapshot(run, name):
    snap = {}
    path = snapshot_path(run, name)
    if os.path.exists(path):
        for line in open(path, encoding="utf-8"):
            parts = line.rstrip("\n").split("\t", 1)
            if len(parts) == 2 and parts[0].isdigit():
                snap[int(parts[0])] = parts[1]
    return snap


def import_hand_edits(run, cards, status, today):
    """Read checkbox lines from the existing report.md. A ticked box the
    status file does not know about becomes fixed, won't fix, or deferred by
    its wording, with a commit hash if the line has one; an unticked box over
    a done status reopens it."""
    snap = read_snapshot(run, "rendered-status.tsv")
    for mid, blocks in cards.items():
        line = status_box(blocks[""])
        if line is None or snap.get(mid) == line or mid in CREDITS:
            continue
        match = CHECKBOX_RE.match(line)
        ticked = match.group(1).lower() == "x"
        text = match.group(2)
        low = text.lower()
        cur = status_row(status, mid)
        sha = re.search(r"\b[0-9a-f]{7,40}\b", text)
        if ticked and cur["status"] not in CLOSED_STATUSES:
            kind = "wont-fix" if "won't fix" in low or "wont fix" in low else "deferred" if "deferred" in low else "fixed"
            ref = sha.group(0) if sha else re.sub(r"^(fixed|won't fix|wont fix|deferred)\s*(in|:)?\s*", "", text, flags=re.I).strip()
            status[mid] = {"status": kind, "ref": ref, "date": today}
        elif ticked and sha and sha.group(0) != cur.get("ref"):
            status[mid] = {**cur, "ref": sha.group(0), "date": today}
        elif not ticked and cur["status"] in CLOSED_STATUSES:
            status[mid] = {"status": "open", "ref": "", "date": today}
    return status


def status_line(status_info):
    status = status_info["status"]
    ref = status_info.get("ref", "")
    date = status_info.get("date", "")
    tail = f" ({date})" if date else ""
    if status == "fixed":
        return "- [x] Fixed" + (f" in {ref}" if ref else "") + tail
    if status == "wont-fix":
        return "- [x] Won't fix" + (f": {ref}" if ref else "") + tail
    if status == "deferred":
        return "- [x] Deferred" + (f": {ref}" if ref else "") + tail
    if status == "in-progress":
        return "- [ ] In progress" + (f": {ref}" if ref else "") + tail
    return "- [ ] Open"


def status_cell(status_info):
    status = status_info["status"]
    ref = status_info.get("ref", "")
    if status == "fixed":
        return "fixed " + ref[:7] if ref else "fixed"
    if status == "open":
        return ""
    return STATUS_WORDS.get(status, status).lower()


def is_pr(entry):
    return str(entry.get("lens", "")).startswith("pr-review") or entry.get("source") == "github"


is_credit = mf.is_credit


def pr_block(comment, heading, with_location=True):
    """The human comment's own words, author, link, replies, and GitHub state."""
    who = f"@{comment.get('author', 'someone')}"
    loc = f"{comment['file']}:{comment['line']}" if comment.get("line") and comment.get("file") not in ("", "(pull request)") else ""
    out = [f"##### {heading}", ""]
    meta = who + (f" on {loc}" if loc and with_location else "") + (f" ([comment]({comment['url']}))" if comment.get("url") else "")
    out += [meta + ":", ""]
    out += ["> " + code_spans(comment.get("claim", "").strip()), ""]
    github_state = comment.get("github_state", "")
    return out + thread_lines(comment.get("replies", ""), [state_word.strip() for state_word in github_state.split(",")] if github_state else [])


THREAD_STATE_WORDS = {
    "resolved": "marked resolved on GitHub",
    "outdated": "outdated on GitHub: the code it was attached to has changed",
    "pending": "in your pending review, not yet submitted",
    "missing": "the comment is no longer on the pull request",
}


def quoted_line(text):
    return "> " + code_spans(" ".join(text.split()).replace("<!--", "&lt;!--"))


def quoted_replies(replies):
    return quoted_line("Replies: " + replies)


def thread_lines(replies, state_words):
    out = [quoted_replies(replies), ""] if replies else []
    if state_words:
        out += ["State: " + "; ".join(THREAD_STATE_WORDS.get(word, word) for word in state_words) + ".", ""]
    return out


def history_line(entry):
    match = RECON["matches"].get(entry["id"])
    if not match or match.get("how") == "carried":
        return ""
    where = f"{report_id(match['prev_finding'])} in the previous review" if match["prev_finding"] else "the previous review"
    if match["prev_status"] == "fixed":
        line = f"Reopened: {where} was marked fixed" + (f" in {match['prev_ref']}" if match["prev_ref"] else "")
        if match.get("cause"):
            lens, loc, claim = (match["cause"].split("|", 2) + ["", "", ""])[:3]
            first = lens.split(",")[0].strip()
            who = phrase_of(NAMES, first) if lens else "a"
            return line + f", but this review's {who} reviewer reported: {claim.rstrip('.')} ({loc})."
        return line + ", and this review found it again."
    if match["prev_status"] in ("wont-fix", "deferred"):
        prior = RECON["prior"].get(entry["id"], {})
        word = "declined" if match["prev_status"] == "wont-fix" else "deferred"
        why = f" ({match['prev_ref']})" if match["prev_ref"] else ""
        if prior.get("outcome") == "answered":
            return f"Raised again: {where} was {word}{why}. " + (prior.get("note") or "The new evidence may answer that reason.")
        return f"Previously {word}{why}: {where}."
    return f"Also reported as {where}."


Choice = namedtuple("Choice", "key label word note options", defaults=("note", False))
CHOICES = [
    Choice("fix", "Fix as recommended", "fix", options=True),
    Choice("noted", "Fix as noted", "fix as noted"),
    Choice("discuss", "Discuss", "discuss"),
    Choice("defer", "Defer", "defer", note="ref"),
    Choice("ignore", "Ignore", "ignore", note="reason"),
    Choice("post", "Post", "post"),
]
CREDIT_CHOICES = [choice._replace(note="note") for key in ("post", "ignore") for choice in CHOICES if choice.key == key]
CHOICE_WORD = {choice.key: choice.word for choice in CHOICES}
LABEL_TO_CHOICE = {choice.label.lower(): choice.key for choice in CHOICES}


def choices_for(mid):
    return CREDIT_CHOICES if mid in CREDITS else CHOICES


def choice_of(mid):
    return INSTR.get(mid, {}).get("choice", "")


def takes_option(key, choices=CHOICES):
    return any(choice.key == key and choice.options for choice in choices)


def instruct_re(choices):
    return re.compile(rf"^({FINDING_REF})=(" + "|".join(choice.key for choice in choices) + r"|none)(\([a-z ,+]+\))?(?::(.*))?$")


INSTRUCT_RE = instruct_re(CHOICES)


def instruct_usage(choices=CHOICES):
    forms = []
    for choice in choices:
        forms.append(f"<finding>={choice.key}[:{choice.note}]")
        if choice.options:
            forms.append(f"<finding>={choice.key}(a)[:{choice.note}]")
    return ", ".join(forms + ["<finding>=none"])


def instruct_help(choices=CHOICES):
    keys = [choice.key + (f", {choice.key}(a) for one labeled alternative" if choice.options else "") for choice in choices]
    return "set a triage instruction: " + ", ".join(keys) + ", or none"


# "Fix as recommended (a)" picks one labeled alternative of a recommendation
# that offers several; "(a, c)" picks more than one.
OPTION_RE = re.compile(r"\s*\(\s*([a-z](?:\s*(?:,|\+|and)\s*[a-z])*)\s*\)\s*$")


def split_option(label):
    """'Fix as recommended (a)' -> ('Fix as recommended', 'a')."""
    match = OPTION_RE.search(label)
    if not match:
        return label.strip(), ""
    return label[: match.start()].strip(), ",".join(re.findall(r"[a-z]", re.sub(r"\band\b", ",", match.group(1))))


def recommendation_options(fix):
    """The labels a recommendation offers, in order: '(a) ... or (b) ...'."""
    return re.findall(r"(?:^|[\s(])\(([a-z])\)\s", fix or "")


def still_open(status):
    return "marked fixed" + (f" in {status['ref']}" if status.get("ref") else "") + "; its thread on GitHub is still open"


def drafted_here(mid):
    return drafted_for(FOUND.get(mid, {}), INSTR.get(mid, {}).get("note", ""), REVIEWED)


def record_posted(mid, text, state, today):
    HELD_TEXTS[mid] = text.strip()
    POSTED[mid] = {**POSTED.get(mid, {}), "state": state, "note": INSTR.get(mid, {}).get("note", ""), "date": today, **drafted_here(mid)}


def note_changed(mid):
    return mid in POSTED and POSTED[mid]["note"] != INSTR.get(mid, {}).get("note", "")


def is_stale(mid):
    return choice_of(mid) == "post" and stale_text(POSTED.get(mid), INSTR.get(mid, {}).get("note", ""))


def is_moved(mid):
    row = POSTED.get(mid, {})
    return choice_of(mid) == "post" and not has_comment(row) and row.get("state") != "edited" and code_moved(row, drafted_here(mid))


def check_posted_anchors():
    for mid in sorted(POSTED):
        if is_moved(mid) and not is_stale(mid):
            print(f"{finding_named(mid, FINDING_IDS)}: code moved since drafting; redraft the posted text", file=sys.stderr)


def check_posted_notes():
    for mid in sorted(POSTED):
        if choice_of(mid) != "post" or not note_changed(mid):
            continue
        name = finding_named(mid, FINDING_IDS)
        if POSTED[mid]["state"] == "edited":
            print(f"warning: {name}: note changed after its posted text was edited; the edit stands", file=sys.stderr)
            POSTED[mid]["note"] = INSTR[mid]["note"]
        else:
            print(f"{name}: note changed; redraft the posted text", file=sys.stderr)


def fence_around(text, shortest):
    return "`" * max([shortest] + [len(fence) + 1 for fence in re.findall(r"^\s*(`{3,})", text, re.M)])


def posted_link(row):
    if not has_comment(row):
        return []
    span = line_span(row["line"], row.get("end_line"))
    where = "in the review body" if row["kind"] == "body" else f"on `{row['path']}" + (f":{span}" if span else "") + "`"
    link = f", [comment]({row['url']})" if row.get("url") else ""
    return [f"Posted {where}{link}" + ("." if row["state"] == "posted" else "; changed since posting."), ""]


def posted_lead(mid):
    lead = lead_of(GROUPS, mid)
    return mid if lead is None else lead


def covered_block(mid):
    lead = lead_of(GROUPS, mid)
    return ["##### Posted", "", f"Covered by {report_name(lead)}.", ""] + posted_link(POSTED.get(lead, {})) + posted_thread_lines(THREADS.get(lead))


def current_posted_text(run, mid):
    return HELD_TEXTS[mid] if mid in HELD_TEXTS else posted_text(run, mid)


def posted_body(text):
    return ["> " + line if line else ">" for line in text.split("\n")]


def posted_block(mid):
    if mid in GROUPS:
        return covered_block(mid)
    text = current_posted_text(RUN, mid)
    if not text:
        body = ["Posted text: not drafted yet."]
    elif is_stale(mid):
        body = ["Posted text: to be redrafted; the note changed."]
    elif is_moved(mid):
        body = ["Posted text: to be redrafted; the code moved."]
    else:
        body = posted_body(text)
    return ["##### Posted", ""] + body + [""] + posted_link(POSTED.get(mid, {})) + posted_thread_lines(THREADS.get(mid)) + close_lines(mid)


def close_lines(mid):
    if mid in CLOSABLE:
        words = still_open(CLOSABLE[mid].status)
        return [words[:1].upper() + words[1:] + ".", ""]
    if mid in KEPT_OPEN and THREADS.get(mid, {}).get("state") == "open":
        reason = KEPT_OPEN[mid]["reason"].strip()
        return [quoted_line("Thread kept open" + (f": {reason}" if reason else "") + "."), ""]
    return []


def thread_states(row):
    return [word for word in (row["state"], "outdated" if row["outdated"] == "1" else "") if word and word != "open"]


def posted_thread_lines(row):
    return thread_lines(joined_replies(row["replies"]), thread_states(row)) if row else []


def quote_break(lines):
    return next((i for i, line in enumerate(lines) if line.strip() and quoted_rest(line) is None), len(lines))


def posted_lines(block):
    return block[next((i for i, line in enumerate(block) if line.strip()), len(block)) :]


def quoted_text(block):
    lines = posted_lines(block)
    run = lines[: quote_break(lines)]
    return "\n".join(quoted_rest(line) or "" for line in run) if run else None


def breaks_quote(block):
    lines = posted_lines(block)
    return any(quoted_rest(line) is not None for line in lines[quote_break(lines) :])


def posted_blocks(cards):
    texts = {mid: quoted_text(blocks.get("Posted", [])) for mid, blocks in cards.items()}
    return {mid: text for mid, text in texts.items() if text is not None and mid not in GROUPS}


def flat(text):
    return " ".join(text.split())


def warn_broken_quote(cards, texts, finding_of):
    for mid in sorted(cards):
        if breaks_quote(cards[mid].get("Posted", [])) and not has_posted_comment(mid):
            texts.pop(mid, None)
            print(
                f"warning: {finding_named(mid, finding_of)}: its Posted text has a line without `>` in the middle; the edit was not read, "
                "and the report shows the stored text again",
                file=sys.stderr,
            )


def import_posted_edits(run, cards, finding_of, today):
    snap = read_snapshot(run, "rendered-posted.tsv")
    texts = posted_blocks(cards)
    warn_broken_quote(cards, texts, finding_of)
    for mid, text in texts.items():
        if flat(text) not in (snap.get(mid), flat(current_posted_text(run, mid))):
            record_posted(mid, text, "edited", today)


def instruction_lines(instruction, choices=CHOICES):
    """The checklist lines, as compared in the snapshot (notes excluded)."""
    instruction = instruction or {}
    choice, note = instruction.get("choice", ""), instruction.get("note", "")
    also = [key for key in instruction.get("also", "").split(",") if key]
    opt = instruction.get("option", "") if takes_option(choice, choices) else ""
    out = []
    for candidate in choices:
        box = "[x]" if candidate.key == choice or candidate.key in also else "[ ]"
        choice_label = candidate.label + (" (" + ", ".join(opt.split(",")) + ")" if candidate.key == choice and opt else "")
        out.append(f"- {box} {choice_label}" + (f": {note}" if candidate.key == choice and note else ""))
    if note and not choice:
        out[0] += f": {note}"
    return out


def instruction_block(instruction, choices=CHOICES):
    """Checklist, a conflict line when two boxes are ticked, and the free-text
    notes. Everything in this block survives re-rendering."""
    instruction = instruction or {}
    out = instruction_lines(instruction, choices) + [""]
    if instruction.get("also"):
        used = next((choice.label for choice in choices if choice.key == instruction.get("choice", "")), "")
        out += [f"More than one instruction is ticked; using {used} until the others are cleared.", ""]
    text = instruction.get("text", "").strip()
    out += ["Notes:" + ((" " + text.split("\n", 1)[0]) if text else "")]
    if text and "\n" in text:
        out += [text.split("\n", 1)[1]]
    out += [""]
    return out


def snapshot_key(lines, text):
    return " | ".join(lines) + " || " + flat(text)


def instruction_key(instruction, choices=CHOICES):
    return snapshot_key(instruction_lines(instruction, choices), (instruction or {}).get("text", ""))


def choice_counts(entries, choices=CHOICES):
    return {choice.key: sum(1 for entry in entries if choice_of(entry["id"]) == choice.key) for choice in choices}


def without_credits(numbered):
    return [entry for entry in numbered if entry["_sec"] != "credit"]


def triage_line(numbered):
    numbered = without_credits(numbered)
    counts = choice_counts(numbered, CHOICES)
    undecided = sum(1 for entry in numbered if entry["_sec"] != "below" and not choice_of(entry["id"]))
    below_open = sum(1 for entry in numbered if entry["_sec"] == "below" and not choice_of(entry["id"]))
    return (
        "Triage: "
        + ", ".join(f"{counts[choice.key]} {choice.word}" for choice in CHOICES)
        + f", {undecided} not decided"
        + (f", {below_open} below the bar left as is." if below_open else ".")
    )


def instruction_fields(block):
    lines, notes, in_notes = [], [], False
    for line in block:
        if CHECKBOX_RE.match(line) and not in_notes:
            lines.append(line.strip())
        elif line.startswith("  ") and lines and not in_notes:
            lines[-1] += " " + line.strip()
        elif line.startswith("Notes:"):
            in_notes = True
            first = line[len("Notes:") :].strip()
            if first:
                notes.append(first)
        elif in_notes and not line.startswith("More than one instruction is ticked"):
            notes.append(line)
    return lines, "\n".join(notes).strip()


def ticked_instruction(lines, choices=CHOICES):
    allowed = {choice.key for choice in choices}
    ticked, refused, note, any_note, option = [], [], "", "", ""
    for line in lines:
        match = re.match(r"^- \[( |x|X)\] ([^:]+?)(?::\s*(.*))?$", line)
        if not match:
            continue
        label, opt = split_option(match.group(2))
        key = LABEL_TO_CHOICE.get(label.lower())
        if match.group(3) and not any_note:
            any_note = match.group(3).strip()
        if match.group(1).lower() == "x" and key and key not in allowed:
            refused.append(label)
        elif match.group(1).lower() == "x" and key:
            if not ticked:
                note, option = (match.group(3) or "").strip(), opt if takes_option(key) else ""
            ticked.append(key)
    return ticked, note if ticked else any_note, option, refused


def choice_labels(choices):
    return " and ".join(choice.label for choice in choices)


def import_instruction_edits(run, cards, ins, finding_of, today):
    """Read Instruction blocks from the existing report.md. A block counts as a
    hand edit only when it differs from what the renderer last wrote
    (rendered-instructions.tsv), so a stale report never undoes a change made
    through --instruct. Returns the changed ids."""
    snap = read_snapshot(run, "rendered-instructions.tsv")
    changed = set()
    for mid, blocks in cards.items():
        lines, text = instruction_fields(blocks.get("Instruction", []))
        if not lines or snap.get(mid) == snapshot_key(lines, text):
            continue
        ticked, note, option, refused = ticked_instruction(lines, choices_for(mid))
        if refused:
            print(
                f"warning: {finding_named(mid, finding_of)} is a credit; dropped the tick on {', '.join(refused)}: only {choice_labels(CREDIT_CHOICES)} apply",
                file=sys.stderr,
            )
        choice, also = (ticked or [""])[0], ",".join(ticked[1:])
        if also:
            print(f"warning: {finding_named(mid, finding_of)} has {len(ticked)} instructions ticked; using {choice}", file=sys.stderr)
        cur = ins.get(mid, {})
        if (
            cur.get("choice", "") != choice
            or cur.get("note", "") != note
            or cur.get("also", "") != also
            or cur.get("option", "") != option
            or flat(cur.get("text", "")) != flat(text)
        ):
            ins[mid] = {"choice": choice, "note": note, "date": today, "also": also, "option": option, "text": text}
            changed.add(mid)
    return changed


def has_posted_comment(mid):
    return has_comment(POSTED.get(posted_lead(mid), {}))


def decided(mid):
    return bool(choice_of(mid)) or status_of(STATUS, mid) != "open" or has_posted_comment(mid)


def md_table(rows):
    """Pipe table with padded columns, the way common formatters align it, so a
    resave with a formatter changes nothing."""
    widths = [max(3, max(len(row[i]) for row in rows)) for i in range(len(rows[0]))]

    def line(row):
        return "| " + " | ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)) + " |"

    sep = "| " + " | ".join("-" * max(3, width) for width in widths) + " |"
    return [line(rows[0]), sep] + [line(row) for row in rows[1:]]


def front_matter_length(lines):
    if lines[0] != "---":
        return 0
    return next((i + 2 for i, line in enumerate(lines[1:]) if line == "---"), len(lines))


def wrap_markdown(text, width):
    """Wrap prose paragraphs and list items; leave headings, tables, code,
    front matter, HTML comments, and bare location lines untouched."""
    if not width:
        return text
    lines = text.split("\n")
    front = front_matter_length(lines)
    out = lines[:front]
    for line, kind in fenced_lines(lines[front:]):
        if kind != PROSE:
            out.append(line)
            continue
        if not line.strip() or line.startswith("#") or line.startswith("|") or line.startswith("<!--") or line == "---" or len(line) <= width:
            out.append(line)
            continue
        if re.match(r"^\S+:\d+(\s|$)", line) and " " not in line.split("  ")[0]:
            out.append(line)
            continue
        if re.match(r"^>\s?( {4}|\t)", line):
            out.append(line)
            continue
        # Code spans never break across lines: hide their spaces while wrapping.
        NB = "\u0001"
        protected = re.sub(r"`[^`]*`|<!--.*?-->", lambda match: match.group(0).replace(" ", NB), line)
        match = re.match(r"^(\s*(?:\d+\.|-)\s+|>\s)(.*)$", protected)
        if match and match.group(1).startswith(">"):
            # The marker goes in as an indent, not as a word, so a first word
            # longer than the width does not leave a bare ">" line.
            wrapped = textwrap.wrap(match.group(2), width=width, initial_indent="> ", subsequent_indent="> ", break_long_words=False, break_on_hyphens=False)
        elif match:
            indent = " " * len(match.group(1))
            wrapped = textwrap.wrap(protected, width=width, subsequent_indent=indent, break_long_words=False, break_on_hyphens=False)
        else:
            wrapped = textwrap.wrap(protected, width=width, break_long_words=False, break_on_hyphens=False)
        out.extend(word.replace(NB, " ") for word in wrapped)
    return "\n".join(out)


def file_spec(flag, spec, finding_of):
    match = re.match(rf"^({FINDING_REF})=(.+)$", spec.strip())
    if not match or not os.path.exists(match.group(2)):
        sys.exit(f"bad {flag} {spec!r}; use <finding>=<path of a text file>")
    return finding_id(match.group(1), finding_of, RUN), open(match.group(2), encoding="utf-8").read()


def posted_draft(spec, finding_of):
    mid, text = file_spec("--posted", spec, finding_of)
    if covered := covered_refusal(GROUPS, mid, finding_of):
        sys.exit(covered)
    if not text.strip():
        sys.exit(f"bad --posted {spec!r}; the file is empty")
    return mid, text


Flags = namedtuple("Flags", "statuses instructions notes drafts")


def checked_flags(args, finding_of):
    return Flags(
        [status_spec(spec, finding_of) for spec in args.set],
        [instruct_spec(spec, finding_of) for spec in args.instruct],
        [file_spec("--note", spec, finding_of) for spec in args.note],
        [posted_draft(spec, finding_of) for spec in args.posted],
    )


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("run")
    parser.add_argument("--target", required=True)
    parser.add_argument("--branch", default="")
    parser.add_argument("--base", default="")
    parser.add_argument("--head", default="HEAD")
    parser.add_argument("--repo", default=".")
    parser.add_argument("--routing", default=ROUTING)
    parser.add_argument("--threshold", type=int, default=80, help="confidence a blocker or major needs for Fix before merging")
    parser.add_argument("--quick", action="store_true", help="quick mode: minors need 80 to be shown")
    parser.add_argument("--summary")
    parser.add_argument("--not-reviewed")
    parser.add_argument("--out")
    parser.add_argument("--date", default="")
    parser.add_argument("--files", default="")
    parser.add_argument("--parts", default="")
    parser.add_argument("--focuses", default="")
    parser.add_argument("--wrap", type=int, default=80, help="wrap prose at this width; 0 disables")
    parser.add_argument("--instruct", action="append", default=[], metavar="<finding>=CHOICE[:NOTE]", help=instruct_help())
    parser.add_argument(
        "--note", action="append", default=[], metavar="<finding>=FILE", help="append the text of FILE as a new paragraph to the finding's Notes"
    )
    parser.add_argument("--posted", action="append", default=[], metavar="<finding>=FILE", help="use the text of FILE as the finding's posted text")
    parser.add_argument(
        "--set", action="append", default=[], metavar="<finding>=STATUS[:REF]", help="set a finding's status: fixed, in-progress, wont-fix, deferred, open"
    )
    return parser.parse_args()


def load_credits(entries):
    global CREDITS
    CREDITS = credit_ids(entries)


def load_triage(run, entries, finding_of, today):
    global STATUS, INSTR, POSTED, HELD_TEXTS, HELD_COMMITS, FOUND, REVIEWED
    load_credits(entries)
    HELD_TEXTS, HELD_COMMITS = {}, []
    FOUND, REVIEWED = {entry["id"]: entry for entry in entries}, reviewed_head(run)
    cards = read_card_blocks(run, finding_of)
    STATUS = {mid: status for mid, status in import_hand_edits(run, cards, read_status(run), today).items() if mid not in CREDITS}
    INSTR = read_instructions(run)
    changed = import_instruction_edits(run, cards, INSTR, finding_of, today)
    mirror_decisions(changed, today)
    POSTED = read_posted(run)
    import_posted_edits(run, cards, finding_of, today)
    return changed


def write_triage(run):
    for mid, text in HELD_TEXTS.items():
        write_text(posted_path(run, mid), text + "\n")
    for repo, mid, state in HELD_COMMITS:
        log_commits(run, repo, mid, state)
    write_instructions(run, INSTR)
    write_status(run, STATUS)
    if POSTED:
        write_posted(run, POSTED)


def status_spec(spec, finding_of):
    match = re.match(rf"^({FINDING_REF})=([a-z-]+)(?::(.*))?$", spec.strip())
    if not match or match.group(2) not in STATUS_WORDS:
        sys.exit(
            f"bad --set {spec!r}; use <finding>=fixed:<sha>, <finding>=wont-fix:<reason>, <finding>=deferred:<ref>, <finding>=in-progress:<files>, <finding>=open"
        )
    mid = finding_id(match.group(1), finding_of, RUN)
    if mid in CREDITS:
        sys.exit(f"{finding_named(mid, finding_of)} is a credit, which has no status")
    return mid, match.group(2), (match.group(3) or "").strip()


def apply_statuses(repo, statuses, today):
    for mid, status, ref in statuses:
        STATUS[mid] = {"status": status, "ref": ref, "date": today}
        HELD_COMMITS.append((repo, mid, STATUS[mid]))


def instruct_spec(spec, finding_of):
    match = INSTRUCT_RE.match(spec.strip())
    if not match or (match.group(3) and not takes_option(match.group(2))):
        sys.exit(f"bad --instruct {spec!r}; use {instruct_usage()}")
    mid = finding_id(match.group(1), finding_of, RUN)
    if match.group(2) != "none" and not any(choice.key == match.group(2) for choice in choices_for(mid)):
        sys.exit(f"bad --instruct {spec!r}; {finding_named(mid, finding_of)} is a credit: use {instruct_usage(CREDIT_CHOICES)}")
    return mid, "" if match.group(2) == "none" else match.group(2), (match.group(4) or "").strip(), split_option("x" + (match.group(3) or ""))[1]


def set_instruction(instruction, today):
    mid, choice, note, option = instruction
    INSTR[mid] = {**INSTR.get(mid, {}), "choice": choice, "note": note, "date": today, "also": "", "option": option}
    return mid


def mirror_decision(mid, today):
    choice, note = INSTR[mid]["choice"], INSTR[mid]["note"]
    cur = status_of(STATUS, mid)
    if choice == "ignore" and cur in ("open", "in-progress"):
        STATUS[mid] = {"status": "wont-fix", "ref": note, "date": today}
    elif choice == "defer" and cur in ("open", "in-progress"):
        STATUS[mid] = {"status": "deferred", "ref": note, "date": today}
    elif choice in ("fix", "noted", "discuss", "") and cur in ("wont-fix", "deferred"):
        STATUS[mid] = {"status": "open", "ref": "", "date": today}


def add_note(mid, add):
    cur = INSTR.setdefault(mid, {"choice": "", "note": "", "date": "", "also": ""})
    cur["text"] = (cur.get("text", "").rstrip() + "\n\n" + add.strip()).strip()


def mirror_decisions(mids, today):
    for mid in mids - CREDITS:
        mirror_decision(mid, today)


def apply_instructions(instructions, notes, today):
    # Ignore and Defer are decisions about the outcome: mirror them into status
    # when the finding is still open; undoing them reopens it.
    mirror_decisions({set_instruction(instruction, today) for instruction in instructions}, today)
    for mid, add in notes:
        add_note(mid, add)


def warn_unlabeled_options(merged, finding_of):
    for entry in merged:
        opt = INSTR.get(entry["id"], {}).get("option", "") if takes_option(choice_of(entry["id"])) else ""
        missing = [option for option in opt.split(",") if option and option not in recommendation_options(entry.get("fix", ""))]
        if missing:
            print(f"warning: {finding_named(entry['id'], finding_of)} picks ({', '.join(missing)}), which its recommendation does not label", file=sys.stderr)


def pr_links(merged):
    ids, links = {entry["id"] for entry in merged}, {}
    for entry in merged:
        duplicate = re.sub(r"\D", "", str(entry.get("duplicate_of", "")))
        if is_pr(entry) and duplicate and int(duplicate) in ids:
            links.setdefault(int(duplicate), []).append(entry)
    return links


UNVERIFIED = {"verdict": "unverified", "confidence": 0, "severity": "", "note": ""}


def credit_section(entry, verdict):
    if not verdict and not has_posted_comment(entry["id"]):
        return "unshown"
    verdict = verdict or dict(UNVERIFIED)
    if verdict["verdict"] == "rejected" and not decided(entry["id"]):
        return "rejected"
    entry["_conf"], entry["_sev"], entry["_v"] = verdict["confidence"] or entry["confidence"], entry["severity"], verdict
    return "credit"


def unverified_section(entry):
    if entry["id"] in PR_LINKS:
        dest = "look"
    elif (entry["severity"] in ("blocker", "major") and entry["confidence"] >= 40) or decided(entry["id"]):
        dest = "below"
    else:
        return "unshown"
    entry["_conf"], entry["_sev"], entry["_v"] = entry["confidence"], entry["severity"], dict(UNVERIFIED)
    return dest


def bar_section(entry, sev, conf, args):
    minor_bar = 80 if args.quick else 60
    if sev in ("blocker", "major") and conf >= args.threshold:
        return "fix"
    if sev == "major" and conf >= 60:
        return "look"
    if sev == "minor" and conf >= minor_bar:
        return "look"
    if sev == "blocker":
        return "confirm"
    if entry["id"] in PR_LINKS:
        return "look"
    if sev == "major" and conf >= 40:
        return "below"
    if decided(entry["id"]):
        return "below"
    return "hidden"


def verified_section(entry, verdict, args):
    if verdict["verdict"] == "rejected" and not decided(entry["id"]):
        return "rejected"
    if verdict["verdict"] == "rejected":
        # A finding the user or the fix flow acted on stays visible when a
        # later verifier rejects it (usually because the fix holds); it
        # keeps the reviewers' own scores, and the note shows as a second opinion.
        verdict = dict(verdict, confidence=entry["confidence"], severity=entry["severity"])
    conf = verdict["confidence"] or entry["confidence"]
    sev = verdict["severity"] if verdict["severity"] in SEV else entry["severity"]
    entry["_conf"], entry["_sev"], entry["_v"] = conf, sev, verdict
    scope_of(entry, verdict)
    match = RECON["matches"].get(entry["id"])
    if match and match.get("how") == "reopened" or (match and match["prev_status"] == "fixed" and match.get("how") != "carried" and conf >= 60):
        return "reopen"
    if (
        match
        and match.get("how") != "carried"
        and match["prev_status"] in ("wont-fix", "deferred")
        and RECON["prior"].get(entry["id"], {}).get("outcome") != "answered"
    ):
        return "declined"
    dest = bar_section(entry, sev, conf, args)
    if dest not in ("fix", "look", "confirm"):
        return dest
    if entry["_debt"]:
        return "debt"
    if entry["_origin"] == "existing":
        return "existing"
    return dest


def section_of(entry, verdict, args):
    if is_pr(entry):
        entry["_conf"], entry["_sev"], entry["_v"] = 100, "major", verdict or {"verdict": "", "confidence": 0, "severity": "", "note": ""}
        return "pr"
    if is_credit(entry):
        return credit_section(entry, verdict)
    scope_of(entry, {})
    return verified_section(entry, verdict, args) if verdict else unverified_section(entry)


OFF_REPORT = ("rejected", "hidden", "unshown")


def route_findings(merged, verdicts, args):
    outcomes = {key: [] for key in [section.key for section in SECTIONS] + list(OFF_REPORT)}
    linked = {comment["id"] for comments in PR_LINKS.values() for comment in comments}
    for entry in merged:
        if entry["id"] not in linked:
            outcomes[section_of(entry, verdicts.get(entry["id"]), args)].append(entry)
    unverified = [entry for entry in merged if not is_pr(entry) and entry["id"] not in verdicts]
    return {section.key: outcomes[section.key] for section in SECTIONS}, unverified, outcomes["rejected"], outcomes["hidden"]


def drop_overlapping_credits(routed):
    defects = [defect for key in DEFECT_SECTIONS for defect in routed[key]]
    kept, dropped = [], []
    for credit in routed["credit"]:
        hit = next((defect for defect in defects if mf.same_lines(credit, defect)), None)
        if hit and not has_posted_comment(credit["id"]):
            dropped.append(credit)
            continue
        if hit:
            credit["_overlaps"] = hit["id"]
        kept.append(credit)
    routed["credit"] = kept
    return dropped


def priority(entry):
    return (-SEV[entry["_sev"]], -entry["_conf"], entry["file"], entry["line"] or 0)


def finding_maker(run, worktree):
    # The home is looked up only when a finding needs an id, so a render that
    # makes none works without a config row and during a rebase.
    if links.is_feature(run):
        return lambda: next_feature_id(hub(worktree), ids.F)
    return lambda: next_id(worktree, ids.F)


def number_sections(routed, finding_of, slices, new_finding):
    # Document order: sections by action; within a section, areas ranked by
    # their most important finding; within an area, by severity then
    # confidence. A finding keeps the id of its row; one without a row gets a
    # new id.
    numbered, ordered_areas = [], {}
    routed["pr"].sort(key=lambda entry: (entry["file"], entry["line"] or 0))
    for section in SECTIONS:
        if section.key != "pr":
            routed[section.key].sort(key=priority)
        by_area = {}
        for entry in routed[section.key]:
            by_area.setdefault(area_of(entry, slices), []).append(entry)
        ordered_areas[section.key] = sorted(by_area.items(), key=lambda item: priority(item[1][0]))
        for area, entries in ordered_areas[section.key]:
            for entry in entries:
                entry["_n"] = finding_of[entry["id"]] if entry["id"] in finding_of else new_finding()
                entry["_sec"] = section.key
                numbered.append(entry)
    return numbered, ordered_areas


def front_matter(args, title, routed):
    front_lines = [
        "---",
        f"title: {title}",
        f"branch: {args.branch}",
        f"base: {args.base}",
        f"head: {args.head}",
        f"date: {args.date}",
        f"run: {os.path.relpath(args.run, args.repo)}",
        f"files: {args.files}",
        f"parts: {args.parts}",
        f"focuses: {args.focuses}",
        "findings: { " + section_counts(routed, ": ") + " }",
        "---",
        "",
    ]
    return [line.rstrip() for line in front_lines]


def glance_rows(numbered, slices):
    def glance_title(entry):
        title = title_of(entry, TITLES)
        return title + " (also on the PR)" if entry["id"] in PR_LINKS else title

    return [["Id", "Finding", "Area", "Focus", "Size", "Action", "Triage", "Status"]] + [
        [
            report_id(entry["_n"]),
            glance_title(entry),
            "Pull request" if is_pr(entry) else area_of(entry, slices),
            phrases(NAMES, sorted(entry["lenses"])),
            size_cell(entry),
            action_of(entry, entry["_sec"]),
            CHOICE_WORD.get(choice_of(entry["id"]), ""),
            status_cell(status_row(STATUS, entry["id"])),
        ]
        for entry in numbered
    ]


def progress_line(numbered):
    done = {
        k: sum(1 for entry in numbered if entry["_sec"] == k and status_of(STATUS, entry["id"]) in CLOSED_STATUSES)
        for k in ("reopen", "pr", "fix", "look", "confirm")
    }
    totals = {k: sum(1 for entry in numbered if entry["_sec"] == k) for k in ("reopen", "pr", "fix", "look", "confirm")}
    prog = f"Progress: {done['fix']} of {totals['fix']} to fix before merging resolved, {done['look']} of {totals['look']} worth a look resolved."
    if totals["reopen"]:
        prog = f"Progress: {done['reopen']} of {totals['reopen']} reopened resolved. " + prog[len("Progress: ") :]
    linked_pr = sum(len(links) for links in PR_LINKS.values())
    if totals["pr"] or linked_pr:
        prog += f" Pull request: {done['pr']} of {totals['pr']} standalone comments resolved, {linked_pr} more linked to findings."
    if totals["confirm"]:
        prog += f" {done['confirm']} of {totals['confirm']} needing confirmation settled."
    return prog


def recorded_commit(previous):
    return previous["prev_ref"] or "no commit recorded"


def previous_list(heading, rows, where):
    return [heading, ""] + [code_spans(f"- {previous['title']} ({report_id(previous['prev_finding'])} there, {where(previous)})") for previous in rows] + [""]


def since_lines(numbered, routed):
    numbered = without_credits(numbered)
    new = sum(1 for entry in numbered if entry["id"] not in RECON["matches"])
    still = sum(
        1
        for entry in numbered
        if entry["id"] in RECON["matches"]
        and status_of(STATUS, entry["id"]) in ("open", "in-progress")
        and RECON["matches"][entry["id"]].get("how") != "reopened"
    )
    resolved = [previous for previous in RECON["unmatched"] if RECON["since"].get(previous["prev_id"], {}).get("outcome") == "resolved"]
    resolved += [
        {
            "title": TITLE_BY_ID.get(pid, ""),
            "prev_finding": RECON["matches"].get(pid, {}).get("prev_finding", ""),
            "prev_ref": RECON["matches"].get(pid, {}).get("prev_ref", ""),
        }
        for pid, recheck in RECON["since"].items()
        if recheck.get("outcome") == "resolved" and RECON["matches"].get(pid, {}).get("how") == "carried" and pid not in CREDITS
    ]
    unchecked = [previous for previous in RECON["unmatched"] if previous["prev_status"] == "fixed" and previous["prev_id"] not in RECON["since"]]
    notfound = [
        previous
        for previous in RECON["unmatched"]
        if previous["prev_status"] in ("open", "in-progress") and RECON["since"].get(previous["prev_id"], {}).get("outcome", "not-found") == "not-found"
    ]
    answered = sum(1 for entry in numbered if RECON["prior"].get(entry["id"], {}).get("outcome") == "answered")
    lines = [
        f"Compared with the previous review, {RECON['label']}:",
        "",
        f"- New: {new}",
        f"- Reopened (marked fixed, found again or failed recheck): {len(routed['reopen'])}",
        f"- Still open: {still}",
        f"- Resolved, confirmed by recheck: {len(resolved)}",
        f"- Not found again, never marked fixed: {len(notfound)}",
        f"- Previously declined and raised again: {len(routed['declined']) + answered}"
        + (f", of which {answered} with evidence that may answer the reason" if answered else ""),
        "",
    ]
    if resolved:
        lines += previous_list("Resolved since the previous review:", resolved, recorded_commit)
    if unchecked:
        lines += previous_list("Marked fixed and not found again, but not yet rechecked:", unchecked, recorded_commit)
    if notfound:
        lines += previous_list("Open in the previous review and not found this time; confirm before closing:", notfound, lambda previous: previous["location"])
    return ["## Since the previous review", ""] + lines


def approval_lines():
    authors = dict.fromkeys(row["author"] for row in APPROVALS.values())
    return [f"Approved by {', '.join('@' + author for author in authors)}.", ""] if authors else []


def section_lines(args, routed, ordered_areas, slices):
    out = []
    for section in SECTIONS:
        sec, areas = section.key, ordered_areas[section.key]
        lead = approval_lines() if sec == "pr" else []
        if not areas and not lead:
            continue
        out += ["---", "", f"## {section.heading}", ""] + lead + ([section.intro(routed[sec]), ""] if section.intro else [])
        for area, entries in areas:
            if sec != "pr":
                out += [f"### {area}", ""]
            for i, entry in enumerate(entries):
                out += [card(entry["_n"], entry, entry["_v"], slices, NAMES, args.repo, args.head, sec), ""]
                if sec in ("reopen", "pr", "fix") and i < len(entries) - 1:
                    out += ["---", ""]
    return out


def about_lines(merged, verdicts, unverified, rejected, hidden_minor, numbered, overlapping):
    low = len(hidden_minor) + sum(1 for entry in unverified if entry["severity"] == "minor" or entry["confidence"] < 40)
    dropped = f" {plural(len(overlapping), 'credit')} dropped for overlapping a confirmed defect." if overlapping else ""
    return [
        "## About this review",
        "",
        f"{len(merged)} findings were raised by the reviewers and merged; {len(verdicts)} were checked by a verifier and {len(rejected)} rejected. {low} minor or low-confidence findings are below the bar and listed only in merged.md.{dropped} Refer to a finding by its id{refer_example(numbered)}; an id stays with its finding. Scores, lens attribution, and evidence: merged.md. Reviewer output: raw/. Verifier notes: verify/.",
        "",
    ]


def refer_example(numbered):
    return f' ("{report_name(numbered[0]["id"])}")' if numbered else ""


def finish_text(text, wrap):
    text = re.sub(r"\{#(\d+)\}", lambda match: report_name(int(match.group(1))), text)
    text = wrap_markdown(text, wrap)
    return re.sub(r"\n{3,}", "\n\n", text)


def render_report(args, merged, verdicts, routed, ordered_areas, numbered, slices, unverified, rejected, hidden_minor, overlapping):
    title = f"Review of {args.target}"
    out = front_matter(args, title, routed) + [f"# {title}", "", "## Summary", "", read_text(args.summary, "(summary pending)"), ""]
    if RECON["label"]:
        out += since_lines(numbered, routed)
    out += ["## Findings at a glance", "", progress_line(numbered), "", triage_line(numbered), ""] + md_table(glance_rows(numbered, slices)) + [""]
    out += section_lines(args, routed, ordered_areas, slices)
    out += ["---", "", "## Not reviewed this run", "", read_text(args.not_reviewed, "(not provided)"), ""]
    out += about_lines(merged, verdicts, unverified, rejected, hidden_minor, numbered, overlapping)
    return finish_text("\n".join(out), args.wrap)


def write_snapshots(run, gen_dir, text, numbered):
    snaps = {
        "rendered-status.tsv": "".join(f"{entry['id']}\t{status_line(status_row(STATUS, entry['id']))}\n" for entry in numbered if entry["id"] not in CREDITS),
        "rendered-instructions.tsv": "".join(f"{entry['id']}\t{instruction_key(INSTR.get(entry['id']), choices_for(entry['id']))}\n" for entry in numbered),
        "rendered-posted.tsv": "".join(f"{mid}\t{flat(posted)}\n" for mid, posted in sorted(posted_blocks(card_blocks(text.split("\n"))).items())),
    }
    os.makedirs(gen_dir, exist_ok=True)
    for name, body in snaps.items():
        open(os.path.join(run, name), "w", encoding="utf-8").write(body)
        open(os.path.join(gen_dir, name), "w", encoding="utf-8").write(body)


def write_report(args, text, numbered):
    outp = args.out or os.path.join(args.run, "report.md")
    # This render's generation: stamped into the report, with its snapshots
    # kept under .render/<generation>/ (the last twenty).
    rdir = os.path.join(args.run, ".render")
    os.makedirs(rdir, exist_ok=True)
    gens = sorted(int(name) for name in os.listdir(rdir) if name.isdigit())
    gen = (gens[-1] + 1) if gens else 1
    stamp = f"<!-- review generation {gen}. Edit the checkboxes, the Notes lines, and the Posted text; everything else is regenerated. -->"
    text = text.replace("\n# ", "\n" + stamp + "\n\n# ", 1) if text.startswith("---") else stamp + "\n\n" + text
    if os.path.exists(outp):
        shutil.copy2(outp, os.path.join(os.path.dirname(outp), "report.prev.md"))
    open(outp, "w", encoding="utf-8").write(text)
    write_snapshots(args.run, os.path.join(rdir, str(gen)), text, numbered)
    for generation in gens[:-19]:
        shutil.rmtree(os.path.join(rdir, str(generation)), ignore_errors=True)
    return outp


def write_numbers(run, numbered, finding_of):
    # A row outlives its finding's card: a finding no longer shown keeps its
    # row as hidden, so it gets the same id back if it reappears.
    shown = {entry["id"] for entry in numbered}
    rows = {entry["_n"]: {"merged_id": str(entry["id"]), "section": entry["_sec"]} for entry in numbered}
    rows.update((finding, {"merged_id": str(mid), "section": "hidden"}) for mid, finding in finding_of.items() if mid not in shown)
    write_number_rows(run, rows)


def report_closable(run):
    global CLOSABLE, KEPT_OPEN
    CLOSABLE, KEPT_OPEN = closable(run), read_kept_open(run)
    for mid, closable_item in CLOSABLE.items():
        print(f"posted {finding_named(mid, FINDING_IDS)}: {still_open(closable_item.status)}", file=sys.stderr)


def main():
    args = parse_args()
    today = args.date or ""
    merged = read_findings(args.run)
    verdicts, slices = read_verdicts(args.run), read_slices(args.run)
    global NAMES, TITLES, RUN, RECON, PR_LINKS, THREADS, APPROVALS, IDNUM, FINDING_IDS, report_id, TITLE_BY_ID, GROUPS
    NAMES, TITLES, RUN, GROUPS = read_plain_names(args.routing), report_titles(args.run), args.run, read_groups(args.run)
    finding_of = read_numbers(args.run)
    load_credits(merged)
    flags = checked_flags(args, finding_of)
    load_triage(args.run, merged, finding_of, today)
    apply_statuses(args.repo, flags.statuses, today)
    apply_instructions(flags.instructions, flags.notes, today)
    for mid, text in flags.drafts:
        record_posted(mid, text, "drafted", today)
    warn_unlabeled_options(merged, finding_of)
    RECON, PR_LINKS, THREADS, APPROVALS = read_reconcile(args.run), pr_links(merged), posted_threads(args.run, POSTED), read_approvals(args.run)
    routed, unverified, rejected, hidden_minor = route_findings(merged, verdicts, args)
    overlapping = drop_overlapping_credits(routed)
    numbered, ordered_areas = number_sections(routed, finding_of, slices, finding_maker(args.run, args.repo))
    IDNUM = {entry["id"]: entry["_n"] for entry in numbered}
    FINDING_IDS = {**finding_of, **IDNUM}
    report_id = report_shortener(args.repo, FINDING_IDS.values())
    TITLE_BY_ID = {entry["id"]: title_of(entry, TITLES) for entry in merged}
    check_posted_notes()
    check_posted_anchors()
    write_triage(args.run)
    report_closable(args.run)
    text = render_report(args, merged, verdicts, routed, ordered_areas, numbered, slices, unverified, rejected, hidden_minor, overlapping)
    outp = write_report(args, text, numbered)
    write_numbers(args.run, numbered, finding_of)
    links.link_if_latest(args.run)
    print(f"report: {outp}; {section_counts(routed, ' ')}, unverified {len(unverified)}, rejected {len(rejected)}", file=sys.stderr)
    print(f"RUN_DIR: {os.path.realpath(args.run)}")


if __name__ == "__main__":
    main()
