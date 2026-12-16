import datetime, json, os, re, subprocess, sys
from collections import namedtuple
import ids, paths, stores
from atomic_files import read_text as read_file, write_text
from loading import load_script, readable
from markdown_text import comma_list, section, table_rows

mf = load_script("merge-findings.py")


def read_text(path, missing="", strip=True):
    return read_file(path, missing, strip)


def merged_key(text):
    return int(text) if text.isdigit() else None


def read_rows(path, key=merged_key):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        rows = [[cell.strip() for cell in line.rstrip("\n").split("\t")] for line in f]
    return [row for row in rows if key(row[0]) is not None]


LINE_BREAKS = re.compile(r"[\t\r\n]")


def tsv_cell(value):
    return LINE_BREAKS.sub(" ", value)


def write_rows(path, header, rows):
    write_text(path, "".join("\t".join(map(tsv_cell, row)) + "\n" for row in [*([header] if header else []), *rows]))


def read_keyed(path, fields, key=merged_key, defaults=None):
    return {
        key(row[0]): {name: value or (defaults or {}).get(name, "") for name, value in zip(fields, row[1:] + [""] * len(fields))}
        for row in read_rows(path, key)
        if len(row) > 1
    }


def write_keyed(path, fields, rows, header="merged_id", order=sorted):
    write_rows(path, (header, *fields) if header else None, ([str(key)] + [rows[key].get(field, "") for field in fields] for key in order(rows)))


FENCE_RE = re.compile(r"^(`{3,}|~{3,})")
QUOTE_RE = re.compile(r"^>\s?")
PROSE, FENCE_LINE, FENCE_BODY = "", "fence", "body"


def quoted_rest(line):
    match = QUOTE_RE.match(line)
    return line[match.end() :] if match else None


def closes_fence(line, fence):
    stripped = line.rstrip()
    return len(stripped) >= len(fence) and stripped == fence[0] * len(stripped)


def fenced_lines(lines):
    fence, quoted = "", False
    for line in lines:
        rest = quoted_rest(line)
        if fence and quoted and rest is None:
            fence = ""
        if fence:
            if closes_fence(rest if quoted else line, fence):
                fence = ""
                yield line, FENCE_LINE
            else:
                yield line, FENCE_BODY
            continue
        quoted = rest is not None
        match = FENCE_RE.match(rest if quoted else line)
        if match:
            fence = match.group(1)
        yield line, FENCE_LINE if match else PROSE


def open_fence(lines):
    fence = ""
    for line, kind in fenced_lines(lines):
        if kind == FENCE_LINE and quoted_rest(line) is None:
            fence = "" if fence else FENCE_RE.match(line).group(1)
    return fence


FINDING_MARKER = re.compile(r"^<!-- finding \S+, merged (\d+),")


def card_anchor(finding, mid, raw):
    return f"<!-- finding {finding}, merged {mid}, verify/{mid}.md, raw: {raw} -->"


def anchor_merged_id(line):
    match = FINDING_MARKER.match(line)
    return int(match.group(1)) if match else None


def card_headings(lines):
    headings, heading = {}, None
    for i, (line, kind) in enumerate(fenced_lines(lines), 1):
        if kind != PROSE:
            continue
        if line.startswith("#### "):
            heading = i
        mid = anchor_merged_id(line)
        if mid is not None and heading is not None:
            headings.setdefault(mid, heading)
    return headings


def line_span(first_line, last_line):
    return f"{first_line}" + (f"-{last_line}" if last_line and last_line != first_line else "")


def review_run(worktree, label=None):
    """The review run (--run LABEL or the latest) when it has a merged report and a target, else None."""
    run = os.path.realpath(paths.run(worktree, label) if label else paths.latest(worktree))
    return run if os.path.exists(merged_path(run)) and os.path.exists(target_path(run)) else None


def merged_path(run):
    return os.path.join(run, "merged.md")


def plan_path(run):
    return os.path.join(run, "plan.md")


def raw_dir(run):
    return os.path.join(run, "raw")


def final_dir(run):
    return os.path.join(run, "final")


def below_path(run):
    return os.path.join(final_dir(run), "below.md")


def summary_path(run):
    return os.path.join(run, "summary.md")


def scope_path(run):
    return os.path.join(run, "scope.md")


RAW_HEAD_BYTES = 800
RAW_LENS_HEADER = re.compile(r"^# (\S+) on", re.M)
RAW_STEM_SUFFIX = re.compile(r"(-part\d+|-\d+)$")


def raw_paths(run):
    directory = raw_dir(run)
    return [os.path.join(directory, name) for name in stores.md_files(directory)]


def raw_head(path):
    with open(path, encoding="utf-8", errors="ignore") as f:
        return f.read(RAW_HEAD_BYTES)


def raw_lens(path, head=None):
    header = RAW_LENS_HEADER.search(raw_head(path) if head is None else head)
    return header.group(1) if header else RAW_STEM_SUFFIX.sub("", os.path.basename(path)[:-3])


def verify_dir(run):
    return os.path.join(run, "verify")


def verify_batches_dir(run):
    return os.path.join(run, "verify-batches")


def verify_file(directory, merged_id):
    return os.path.join(directory, f"{merged_id}.md")


def verify_path(run, merged_id):
    return verify_file(verify_dir(run), merged_id)


def final_verify_path(run, new_id):
    return verify_path(final_dir(run), new_id)


VERIFY_FILE = re.compile(r"^(\d+)\.md$")
VERDICT_LINE = re.compile(r"^\s*id:\s*(\d+)\s*\|(.*)$")


def numbered_files(directory):
    names = os.listdir(directory) if os.path.isdir(directory) else []
    return {int(match.group(1)): os.path.join(directory, match.group(0)) for match in map(VERIFY_FILE.match, names) if match}


def numbered_paths(directory):
    return [path for _, path in sorted(numbered_files(directory).items())]


def batch_paths(run):
    return numbered_paths(verify_batches_dir(run))


def verdict_field(text, key, default="", stop="|\n"):
    match = re.search(rf"{key}:\s*([^{stop}]+)", text)
    return match.group(1).strip() if match else default


def verdict_bar(text):
    match = re.search(r"^bar:\s*(.*)$", text, re.M)
    return match.group(1) if match else None


MODEL_LINE = re.compile(r"^model:[^\n]*", re.M)
FINDINGS_LINE = re.compile(r"^findings:(.*)$", re.M)
ModelLine = namedtuple("ModelLine", "model batch")
UNKNOWN_MODEL = "?"


def model_line(text):
    match = MODEL_LINE.search(text)
    line = match.group(0) if match else ""
    model, batch = (verdict_field(line, field, stop=" \n") for field in ModelLine._fields)
    return ModelLine(model or UNKNOWN_MODEL, batch)


def model_line_text(line):
    fields = [("model", line.model or UNKNOWN_MODEL), ("batch", line.batch)]
    return "  ".join(f"{field}: {value}" for field, value in fields if value)


def split_batch(text):
    header, _, reply = text.partition("\n\n")
    return header, reply


def batch_findings(header):
    listed = FINDINGS_LINE.search(header)
    return list(dict.fromkeys(int(digits) for digits in re.findall(r"\d+", listed.group(1)))) if listed else []


def parse_verdict(text):
    conf = re.sub(r"\D", "", verdict_field(text, "confidence", "0")) or "0"
    return {
        "verdict": verdict_field(text, "verdict", "confirmed").lower(),
        "confidence": int(conf),
        "severity": verdict_field(text, "severity").lower(),
        "note": verdict_field(text, "note", stop="\n"),
        "origin": verdict_field(text, "origin").lower(),
        "fix_size": verdict_field(text, "fix_size").lower(),
    }


def read_verdicts(run):
    verdicts = {merged_id: parse_verdict(read_text(path)) for merged_id, path in numbered_files(verify_dir(run)).items()}
    for line in read_text(os.path.join(run, "verdicts.txt")).splitlines():
        match = VERDICT_LINE.match(line)
        if match:
            verdicts.setdefault(int(match.group(1)), parse_verdict(match.group(2)))
    return verdicts


def report_path(run):
    return os.path.join(run, "report.md")


def report_lines(run):
    text = read_text(report_path(run), missing=None, strip=False)
    return [] if text is None else text.split("\n")


def report_time(run):
    path = report_path(run)
    return datetime.datetime.fromtimestamp(os.path.getmtime(path)) if os.path.exists(path) else None


def target_path(run):
    return os.path.join(run, "target.txt")


def final_report_path(run):
    return os.path.join(run, "final-review-report.md")


def entry_id(entry):
    digits = re.sub(r"\D", "", str(entry.get("id", "")))
    return int(digits) if digits else None


def raw_entries(path, source="merged"):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    return [entry for block in mf.parse_blocks(text) for entry in mf.parse_entries(block, source)]


def read_merged(path):
    out = []
    for entry in raw_entries(path):
        srcs = comma_list(str(entry.get("sources", "")))
        entry = mf.norm(entry)
        entry["id"] = entry_id(entry) or 0
        if srcs:
            entry["sources"] = srcs
        out.append(entry)
    return out


def read_overrides(run):
    overrides = {}
    directory = os.path.join(run, "overrides")
    if not os.path.isdir(directory):
        return overrides
    for name in sorted(os.listdir(directory)):
        match = re.match(r"^(\d+)\.md$", name)
        if not match:
            continue
        text = read_text(os.path.join(directory, name), strip=False)
        entries = mf.parse_entries(
            ["- lens: override"] + ["  " + line if not line.startswith("  ") and line.strip() else line for line in text.splitlines()], name
        )
        if entries:
            entry = entries[0]
            entry.pop("lens", None)
            entry.pop("_source", None)
            overrides[int(match.group(1))] = {k: v for k, v in entry.items() if v}
    return overrides


def read_findings(run):
    overrides = read_overrides(run)
    merged = read_merged(merged_path(run))
    for entry in merged:
        over = overrides.get(entry["id"], {})
        for key, val in over.items():
            entry[key] = int(re.sub(r"\D", "", val) or 0) if key in ("line", "end_line") else val
        if "line" in over and "end_line" not in over:
            entry["end_line"] = entry["line"]
    return merged


def credit_ids(entries):
    return {entry["id"] for entry in entries if mf.is_credit(entry)}


def read_titles(run):
    titles = {}
    for line in read_text(os.path.join(run, "titles.tsv"), strip=False).splitlines():
        parts = line.split("\t", 1)
        if len(parts) == 2 and parts[0].isdigit():
            titles[int(parts[0])] = parts[1].strip()
    return titles


def report_titles(run):
    titles = read_titles(run)
    titles.update({mid: over["title"] for mid, over in read_overrides(run).items() if "title" in over})
    return titles


def title_of(entry, titles):
    title = titles.get(entry["id"]) or entry.get("title") or ""
    if not title:
        title = entry.get("claim", "").split(". ")[0].split(", so ")[0].split(", but ")[0].rstrip(".")
    return title.rstrip(". ")


def report_title(run, mid):
    """A finding's title as the run's report shows it, or None when merged.md does not hold it."""
    entry = next((entry for entry in read_findings(run) if entry["id"] == mid), None)
    return title_of(entry, report_titles(run)) if entry else None


STATUS_FIELDS = ("status", "ref", "date")
STATUS_DEFAULTS = {"status": "open"}
CLOSED_STATUSES = ("fixed", "wont-fix", "deferred")


def status_path(run):
    return os.path.join(run, "status.tsv")


def read_status(run):
    """status.tsv: merged id, status, ref (commit, ticket, or reason), date."""
    return read_keyed(status_path(run), STATUS_FIELDS, defaults=STATUS_DEFAULTS)


def write_status(run, status):
    write_keyed(status_path(run), STATUS_FIELDS, status)


def status_row(status, mid):
    return status.get(mid, {name: STATUS_DEFAULTS.get(name, "") for name in STATUS_FIELDS})


def status_of(status, mid):
    return status_row(status, mid)["status"]


COMMIT_TOKEN = re.compile(r"\b[0-9a-f]{7,40}\b")


def commits_named(repo, text):
    toks = COMMIT_TOKEN.findall(text)
    if not toks:
        return []
    result = subprocess.run(
        ["git", "-C", repo, "cat-file", "--batch-check=%(objectname) %(objecttype)"],
        input="".join(token + "^{commit}\n" for token in toks),
        capture_output=True,
        text=True,
    )
    return [parts[0] for parts in (line.split() for line in result.stdout.splitlines()) if len(parts) == 2 and parts[1] == "commit"]


def commits_unknown(repo, text):
    known = commits_named(repo, text)
    return list(dict.fromkeys(token for token in COMMIT_TOKEN.findall(text) if not any(known_sha.startswith(token) for known_sha in known)))


def commits_path(run):
    return os.path.join(run, "commits.tsv")


def log_commits(run, repo, mid, state):
    shas = commits_named(repo, state.get("ref", ""))
    if not shas:
        return
    path = commits_path(run)
    have = {tuple(row[:2]) for row in read_rows(path)}
    new = [sha for sha in shas if (str(mid), sha) not in have]
    if not new:
        return
    with open(path, "a", encoding="utf-8") as f:
        if not os.path.exists(path) or os.path.getsize(path) == 0:
            f.write("merged_id\tcommit\tstatus\tdate\n")
        for sha in new:
            f.write(f"{mid}\t{sha}\t{state['status']}\t{state.get('date', '')}\n")


INSTRUCTION_FIELDS = ("choice", "note", "date", "also", "option")


def instructions_path(run):
    return os.path.join(run, "instructions.tsv")


def read_instructions(run):
    """instructions.tsv: merged id, choice (fix|discuss|defer|ignore or empty),
    note, date, also (other ticked choices, comma separated), option (the
    labeled alternatives of the recommendation to follow, comma separated,
    only with fix). Free-text notes live in notes/<merged id>.md."""
    instructions = read_keyed(instructions_path(run), INSTRUCTION_FIELDS)
    notes_dir = os.path.join(run, "notes")
    if os.path.isdir(notes_dir):
        for name in os.listdir(notes_dir):
            match = re.match(r"^(\d+)\.md$", name)
            if match:
                txt = read_text(os.path.join(notes_dir, name))
                if txt:
                    instructions.setdefault(int(match.group(1)), {"choice": "", "note": "", "date": "", "also": ""})["text"] = txt
    return instructions


def write_instructions(run, instructions):
    write_keyed(
        instructions_path(run),
        INSTRUCTION_FIELDS,
        {mid: instruction for mid, instruction in instructions.items() if instruction.get("choice") or instruction.get("note") or instruction.get("also")},
    )
    notes_dir = os.path.join(run, "notes")
    for mid, instruction in instructions.items():
        note_path = os.path.join(notes_dir, f"{mid}.md")
        if instruction.get("text"):
            write_text(note_path, instruction["text"].strip() + "\n")
        elif os.path.exists(note_path):
            os.remove(note_path)


DRAFT_ANCHOR = ("draft_path", "draft_line", "draft_end_line")
DRAFT_FIELDS = (*DRAFT_ANCHOR, "draft_commit")
POSTED_FIELDS = ("state", "note", "date", "thread_id", "comment_id", "url", "path", "line", "end_line", "side", "kind", "review_id", *DRAFT_FIELDS)


def read_posted(run):
    return read_keyed(os.path.join(run, "posted.tsv"), POSTED_FIELDS)


def write_posted(run, rows):
    write_keyed(os.path.join(run, "posted.tsv"), POSTED_FIELDS, rows)


def has_comment(row):
    return bool(row.get("kind"))


def is_posted(row):
    return has_comment(row) and row.get("state") == "posted"


def has_thread(row):
    return has_comment(row) and row["kind"] != "body" and bool(row.get("comment_id"))


def stale_text(row, note):
    return bool(row) and row["note"] != note and row["state"] != "edited"


def review_ids(rows):
    return {row["review_id"] for row in rows.values() if row.get("review_id")}


def placement(note):
    if re.search(r"\bin the review body\b", note, re.I):
        return {"kind": "body"}
    for token in re.findall(r"\bon\s+`?([^\s`,;]+)", note):
        match = re.match(r"^([^:]*[/.][^:]*?)(?::(\d+)(?:-(\d+))?)?$", token.rstrip(".:;)"))
        if match:
            line = int(match.group(2)) if match.group(2) else None
            return {"path": match.group(1), "line": line, "end_line": int(match.group(3) or line or 0) or None}
    return None


def located(entry, note):
    placed = placement(note)
    if placed and placed.get("kind") == "body":
        return None
    return (placed["path"], placed["line"], placed["end_line"]) if placed else (entry.get("file"), entry.get("line"), entry.get("end_line"))


def same_commit(left, right):
    return bool(left and right) and (left.startswith(right) or right.startswith(left))


Target = namedtuple("Target", "target base head")


def read_target(run):
    path = target_path(run)
    lines = [line.strip() for line in read_text(path, strip=False).splitlines()]
    return Target(*(lines + ["", "", ""])[:3])


def reviewed_head(run):
    return read_target(run).head


Slice = namedtuple("Slice", "label summary")
Slices = namedtuple("Slices", "by_name order seams")
Seam = namedtuple("Seam", "source target crosses")
SLICE_NAME = re.compile(r"^- name:\s*(.+)$")
SEAM = re.compile(r"^-\s*`?([^`\s]+?)`?\s*->\s*`?([^`\s:]+?)`?\s*:\s*(.+?)\s*$")
SLICE_FIELD = re.compile(r"^(\w+):\s*(.*)$")


def name_as_label(name):
    return name.replace("-", " ").capitalize()


def indent_of(line):
    return len(line) - len(line.lstrip())


def slice_fields(lines):
    fields, cur, key, indent = {}, None, None, None
    for line in lines:
        match = SLICE_NAME.match(line)
        if match:
            cur, key, indent = fields.setdefault(match.group(1).strip(), {}), None, None
            continue
        if line.startswith("#"):
            cur = None
            continue
        if cur is None or not line.strip():
            continue
        match = SLICE_FIELD.match(line.strip())
        if match and (indent is None or indent_of(line) <= indent):
            key, indent = match.group(1), indent_of(line)
            cur[key] = match.group(2).strip()
        elif key:
            cur[key] = f"{cur[key]} {line.strip()}".strip()
    return fields


def read_slices(run):
    text = read_text(os.path.join(run, "slices.md"))
    by_name = {name: Slice(fields.get("label") or name_as_label(name), fields.get("summary", "")) for name, fields in slice_fields(text.splitlines()).items()}
    order = [name for name in dict.fromkeys(re.split(r"[\s,`]+", section(text, "Order"))) if name in by_name]
    return Slices(by_name, order, [Seam(*match.groups()) for match in map(SEAM.match, section(text, "Seams").splitlines()) if match])


def label_of(slices, name):
    return slices.by_name[name].label if name in slices.by_name else name_as_label(name)


Instance = namedtuple("Instance", "lens scope raw")
NotRun = namedtuple("NotRun", "lens cause")


def plan_table(run, heading):
    text = read_text(plan_path(run), None)
    return None if text is None else table_rows(section(text, heading))


def read_instances(run):
    rows = plan_table(run, "Instances")
    return None if rows is None else [Instance(row["lens"], row["scope"], row["raw file"]) for row in rows]


def read_not_run(run):
    return [NotRun(row.get("lens", "").strip("`"), row.get("cause", "")) for row in plan_table(run, "Not run") or []]


def included_files(run):
    lines = read_text(os.path.join(run, "files.tsv")).splitlines()
    head = lines[0].split("\t") if lines else []
    return [row["file"] for row in (dict(zip(head, line.split("\t"))) for line in lines[1:]) if not row.get("excluded", "").strip()]


def drafted_for(entry, note, commit):
    path, line, end = located(entry, note) or ("", None, None)
    first_line, last_line = sorted((line, end or line)) if line else (None, None)
    return {"draft_path": path or "", "draft_line": str(first_line or ""), "draft_end_line": str(last_line or ""), "draft_commit": commit}


def code_moved(row, now):
    if not row.get("draft_commit"):
        return False
    return not same_commit(row["draft_commit"], now["draft_commit"]) or any(row.get(field, "") != now[field] for field in DRAFT_ANCHOR)


def posted_path(run, mid):
    return os.path.join(run, "posted", f"{mid}.md")


def review_text_path(run):
    return os.path.join(run, "posted", "review.md")


RUN_STATES = ("pending", "submitted")
KEPT_STATES = (*RUN_STATES, "earlier")
KEPT_BODY = re.compile(rf"^({'|'.join(KEPT_STATES)})-(\d+)\.md$")


def kept_body_path(run, review_id, state="pending"):
    return os.path.join(run, "posted", f"{state}-{review_id}.md")


def kept_body_ids(run, states=KEPT_STATES):
    folder = os.path.join(run, "posted")
    return {match.group(2) for match in map(KEPT_BODY.match, os.listdir(folder) if os.path.isdir(folder) else []) if match and match.group(1) in states}


def kept_body_text(run, review_id):
    return next((text for text in (read_text(kept_body_path(run, review_id, state), None) for state in KEPT_STATES) if text is not None), "")


def record_submitted(run, review_id):
    pending, submitted = kept_body_path(run, review_id), kept_body_path(run, review_id, "submitted")
    if os.path.exists(pending):
        os.replace(pending, submitted)
    else:
        write_text(submitted, "\n")


def own_reviews(run, rows):
    return review_ids(rows) | kept_body_ids(run)


def draft_path(run, mid):
    return os.path.join(run, "posted", f"draft-{mid}.md")


def posted_text(run, mid):
    return read_text(posted_path(run, mid))


def close_text_path(run, mid):
    return os.path.join(run, "posted", f"close-{mid}.md")


THREAD_FIELDS = ("comment_id", "thread_id", "state", "outdated", "can_resolve", "line", "replies", "date", "by_viewer")


def threads_path(run):
    return os.path.join(run, "pr", "threads.tsv")


def reply_line(author, text):
    return f"@{author}: {' '.join(text.split())}"


def joined_replies(replies):
    return "; ".join(reply_line(author, text) for author, text in replies)


def replies_cell(replies):
    return json.dumps([list(reply) for reply in replies], ensure_ascii=False) if replies else ""


def is_reply(reply):
    return isinstance(reply, list) and len(reply) == 2 and all(isinstance(part, str) for part in reply)


def cell_replies(cell):
    replies = json.loads(cell) if cell else []
    if not (isinstance(replies, list) and all(map(is_reply, replies))):
        raise ValueError("replies are not a list of author and text pairs")
    return [tuple(reply) for reply in replies]


def read_threads(run):
    rows = {}
    for mid, row in read_keyed(threads_path(run), THREAD_FIELDS).items():
        try:
            rows[mid] = {**row, "replies": cell_replies(row["replies"])}
        except ValueError:
            print(f"warning: skipped the row of merged id {mid} in {threads_path(run)}: its replies are unreadable", file=sys.stderr)
    return rows


def write_threads(run, rows):
    write_keyed(threads_path(run), THREAD_FIELDS, {mid: {**row, "replies": replies_cell(row.get("replies", []))} for mid, row in rows.items()})


APPROVAL_FIELDS = ("author", "date")


def approvals_path(run):
    return os.path.join(run, "pr", "approvals.tsv")


def read_approvals(run):
    return read_keyed(approvals_path(run), APPROVAL_FIELDS)


def write_approvals(run, rows):
    write_keyed(approvals_path(run), APPROVAL_FIELDS, rows, header="review_id", order=list)


def posted_threads(run, posted):
    return {mid: row for mid, row in read_threads(run).items() if row["comment_id"] == posted.get(mid, {}).get("comment_id")}


KEPT_OPEN_FIELDS = ("reason", "date")


def kept_open_path(run):
    return os.path.join(run, "posted", "keep.tsv")


def read_kept_open(run):
    return read_keyed(kept_open_path(run), KEPT_OPEN_FIELDS)


def write_kept_open(run, rows):
    write_keyed(kept_open_path(run), KEPT_OPEN_FIELDS, rows)


GROUP_FIELDS = ("lead", "date")


def groups_path(run):
    return os.path.join(run, "posted", "groups.tsv")


def read_groups(run):
    """groups.tsv: merged id of a covered member, the merged id of the lead whose comment covers it, date."""
    return read_keyed(groups_path(run), GROUP_FIELDS)


def write_groups(run, rows):
    write_keyed(groups_path(run), GROUP_FIELDS, rows)


def lead_of(groups, mid):
    return merged_key(groups[mid]["lead"]) if mid in groups else None


def numbered(mid, finding_of):
    return finding_of.get(mid) or f"the finding with merged id {mid}"


def in_number_order(mids, finding_of):
    position = {mid: i for i, mid in enumerate(finding_of)}
    return sorted(mids, key=lambda mid: position.get(mid, len(position)))


def findings_word(findings):
    return f"findings {', '.join(findings)}"


def covered_refusal(groups, mid, finding_of):
    lead = lead_of(groups, mid)
    if lead is None:
        return None
    return f"{numbered(mid, finding_of)} is covered by {numbered(lead, finding_of)}; draft it under {numbered(lead, finding_of)}"


def members_of(groups):
    leads = {}
    for mid in sorted(groups):
        lead = lead_of(groups, mid)
        if lead is not None:
            leads.setdefault(lead, []).append(mid)
    return leads


Closable = namedtuple("Closable", "posted status thread")


def is_open_and_ours(thread):
    return thread.get("state") == "open" and thread.get("by_viewer") == "1"


def all_fixed(status, mids):
    return all(status_of(status, mid) == "fixed" for mid in mids)


def closable(run):
    posted, status, kept, members = read_posted(run), read_status(run), read_kept_open(run), members_of(read_groups(run))
    threads = posted_threads(run, posted)
    credits = credit_ids(read_findings(run))
    return {
        mid: Closable(row, status[mid], threads[mid])
        for mid, row in sorted(posted.items())
        if has_thread(row)
        and mid not in credits
        and mid not in kept
        and all_fixed(status, [mid, *members.get(mid, [])])
        and is_open_and_ours(threads.get(mid, {}))
    }


NUMBER_FIELDS = ("merged_id", "section")


def numbers_path(run):
    return os.path.join(run, "numbers.tsv")


def is_finding_id(text):
    parsed = ids.parse(text)
    return bool(parsed) and parsed.kind == ids.F and not parsed.parts


def number_row(path, cells):
    finding, mid, section = (cells + ["", ""])[:3]
    if not is_finding_id(finding):
        sys.exit(f"{path}: {finding!r} is not a finding id")
    if merged_key(mid) is None:
        sys.exit(f"{path}: {mid!r} is not a merged id")
    return finding, int(mid), section


def number_rows(run):
    """numbers.tsv after its header, one row per finding a render has shown: finding id, merged id, section."""
    path = numbers_path(run)
    return [number_row(path, row) for row in read_rows(path, key=lambda cell: cell or None)[1:]]


def read_numbers(run):
    return {mid: finding for finding, mid, _ in number_rows(run)}


TRIAGE_SECTIONS = ("fix", "look", "existing", "debt")


def read_sections(run):
    return {mid: section for _, mid, section in number_rows(run)}


CLOSED_CHOICE = {"defer", "ignore"}


def load_findings(run):
    return {entry_id(entry): entry for entry in raw_entries(merged_path(run)) if entry_id(entry) is not None and not mf.is_credit(entry)}


def review_state(run):
    status = read_status(run)
    instr = {mid: instruction["choice"] for mid, instruction in read_instructions(run).items()}
    return status, instr, read_numbers(run)


def plain_choice(instr, mid):
    return re.sub(r"\(.*\)$", "", instr.get(mid, ""))


def is_open(mid, status, instr):
    return status_of(status, mid) not in CLOSED_STATUSES and plain_choice(instr, mid) not in CLOSED_CHOICE


def open_findings(findings, status, instr, finding_of):
    """Merged ids of the findings with a row that are still open, in report order."""
    return in_number_order([mid for mid in findings if mid in finding_of and is_open(mid, status, instr)], finding_of)


def open_count(run):
    return len(open_findings(load_findings(run), *review_state(run)))


def unmarked_findings(findings, status, instr, finding_of, sections):
    """Merged ids of open findings with a row and no choice yet, in a report section to triage."""
    return [mid for mid in open_findings(findings, status, instr, finding_of) if not plain_choice(instr, mid) and sections.get(mid) in TRIAGE_SECTIONS]


def unmarked(run):
    return unmarked_findings(load_findings(run), *review_state(run), read_sections(run))


def write_number_rows(run, rows):
    write_keyed(numbers_path(run), NUMBER_FIELDS, rows, header="finding", order=list)


def runs_of(worktree):
    runs = paths.runs_dir(worktree)
    return [os.path.join(runs, label) for label in sorted(os.listdir(runs))] if os.path.isdir(runs) else []


def finding_ids_in_runs(worktree):
    """The finding ids of every run of worktree; a run whose numbers.tsv cannot be read adds none."""
    return list(dict.fromkeys(finding for run in runs_of(worktree) for finding, _, _ in readable(number_rows, run)))


def finding_title(worktrees, finding):
    """The title of a finding in the newest run of worktrees whose numbers.tsv
    holds it, or None. A run or a worktree that cannot be read is passed over."""
    every_run = (run for worktree in worktrees for run in readable(runs_of, worktree))
    for run in sorted(every_run, key=run_label, reverse=True):
        mid = next((mid for numbered, mid, _ in readable(number_rows, run) if numbered == finding), None)
        if mid is not None:
            return readable(lambda path: report_title(path, mid), run) or None
    return None


# A typed word has no slots: a slot's ":" cannot be told from a flag's own separator.
FINDING_REF = rf"(?:{ids.pattern(ids.F)}|[0-9A-Za-z]+(?:-[0-9A-Za-z]+)?)"


def finding_texts(text):
    """The finding texts of a comma-separated list, or None when it is not one.
    A canonical id is matched whole, since its branch slot may hold a comma."""
    return re.findall(FINDING_REF, text) if re.fullmatch(rf"{FINDING_REF}(?:,{FINDING_REF})*", text) else None


def finding_id(text, finding_of, run):
    by_finding = {finding: mid for mid, finding in finding_of.items()}
    found = [finding for finding in ids.resolve(text, by_finding, ids.F) if finding in by_finding]
    if not found:
        sys.exit(ids.short_prefix_refusal(text, ids.F) or f"{text} names no finding of this run; its findings are in {numbers_path(run)}")
    if len(found) > 1:
        sys.exit(f"{text} names more than one finding; give one of them: {' or '.join(found)}")
    return by_finding[found[0]]


def reconcile_path(run, name):
    return os.path.join(run, "reconcile", name)


def run_label(run):
    return os.path.basename(os.path.normpath(os.path.realpath(run)))


def write_previous(run, label):
    write_text(reconcile_path(run, "previous.txt"), label + "\n")


def previous_state(status, finding_of, mid):
    row = status_row(status, mid)
    return {"prev_finding": finding_of.get(mid, ""), "prev_status": row["status"], "prev_ref": row["ref"]}


MATCH_FIELDS = ("prev_id", "how", "prev_finding", "prev_status", "prev_ref", "cause")


def read_matches(run):
    return read_keyed(reconcile_path(run, "matches.tsv"), MATCH_FIELDS)


def write_matches(run, rows):
    write_keyed(reconcile_path(run, "matches.tsv"), MATCH_FIELDS, rows, header="cur_id", order=list)


UNMATCHED_FIELDS = ("prev_finding", "prev_status", "prev_ref", "location", "title")


def read_unmatched(run):
    return read_keyed(reconcile_path(run, "unmatched.tsv"), UNMATCHED_FIELDS)


def write_unmatched(run, rows):
    write_keyed(reconcile_path(run, "unmatched.tsv"), UNMATCHED_FIELDS, rows, header="prev_id")


OUTCOME_FIELDS = ("outcome", "note")


def read_since(run):
    return read_keyed(reconcile_path(run, "since.tsv"), OUTCOME_FIELDS)


def read_prior(run):
    return read_keyed(reconcile_path(run, "prior.tsv"), OUTCOME_FIELDS)


def appended_path(run):
    return reconcile_path(run, "appended.tsv")


def read_appended(run):
    return {int(row[0]) for row in read_rows(appended_path(run))}


def write_appended(run, ids):
    write_rows(appended_path(run), ["merged_id"], ([str(mid)] for mid in sorted(set(ids))))


APPENDED_MAP_FIELDS = ("merged_id",)


def appended_map_path(run):
    return reconcile_path(run, "appended-map.tsv")


def read_appended_map(run):
    return {new: int(row["merged_id"]) for new, row in read_keyed(appended_map_path(run), APPENDED_MAP_FIELDS).items() if row["merged_id"].isdigit()}


def write_appended_map(run, amap):
    write_keyed(appended_map_path(run), APPENDED_MAP_FIELDS, {new: {"merged_id": str(mid)} for new, mid in amap.items()}, header="new_id", order=list)


CARRIED = ("carried", "reopened", "recheck")


def previous_run(run):
    label = read_text(reconcile_path(run, "previous.txt"))
    return os.path.join(os.path.dirname(os.path.realpath(run)), label) if label else ""


def run_chain(run):
    """The run and the runs it was seeded from, latest first."""
    chain = [run]
    while (prev := previous_run(chain[-1])) and prev not in chain and os.path.exists(merged_path(prev)):
        chain.append(prev)
    return chain


def found_on(run, mid):
    match = read_matches(run).get(mid)
    if not (match and match["how"] in CARRIED):
        return reviewed_head(run)
    prev = previous_run(run)
    return found_on(prev, merged_key(match["prev_id"])) if os.path.isdir(prev) else ""


def read_reconcile(run):
    return {
        "label": read_text(reconcile_path(run, "previous.txt")),
        "matches": read_matches(run),
        "prior": read_prior(run),
        "since": read_since(run),
        "unmatched": [{"prev_id": pid, **row} for pid, row in read_unmatched(run).items()],
    }
