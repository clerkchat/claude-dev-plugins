#!/usr/bin/env python3
"""Parse ```findings blocks from lens agent output files and merge duplicates.

Usage: merge-findings.py RAW_DIR [-o merged.md] [--json merged.json]
       [--readable so-far.md --title "..." --pending "part a, part b"]

--readable renders the merged findings as prose for a reader, grouped by
severity, with no scores or tags, in the same shape as the final report. It is
meant for a mid-run "what have we found so far" view, so it states that the
findings are unverified and lists the parts still pending.

Findings are the list entries inside fenced blocks that open with ```findings.
Each entry starts with "- lens:" and continues with "  key: value" lines; a value
may wrap onto following lines that are indented deeper than the key. Two
findings merge when they name the same file, their line ranges overlap or sit
within 3 lines of each other, and their titles share enough words to read as the
same defect. A finding joins a merged entry only through one of its members' own
ranges, never the entry's joined range, so findings along a long function do not
chain into one entry. The merged entry keeps the highest severity
and confidence, the union of lenses, slices, and evidence, and the claim of the
highest-confidence source. Of the scope labels it keeps the origin closest to
the branch (new, then worsened, then existing), the largest fix size, and every
distinct follow-up. Merged tech-debt findings keep the larger `saves`
estimate. A tech-debt finding (one with a `debt` label) never merges
with a finding about a defect, so a cleanup proposal cannot hide a bug on the
same lines or take over its text. Output is Markdown in the same entry format plus a
per-lens merge count, so a verifier or a human can read it unchanged.
"""

import argparse, json, os, re, sys
from collections import defaultdict

SEVERITY_RANK = {"blocker": 3, "major": 2, "minor": 1}
FIELDS = [
    "id",
    "sources",
    "source",
    "author",
    "url",
    "github_id",
    "replies",
    "github_state",
    "duplicate_of",
    "related_to",
    "lens",
    "slice",
    "severity",
    "confidence",
    "file",
    "line",
    "end_line",
    "title",
    "surfaced_by",
    "origin",
    "fix_size",
    "follow_up",
    "debt",
    "saves",
    "claim",
    "context",
    "what_changed",
    "scenario",
    "steps",
    "impact",
    "uncertainty",
    "snippet",
    "fix",
    "evidence",
    "caveat",
]
LIST_FIELDS = {"steps"}
ORIGIN_RANK = {"new": 3, "worsened": 2, "existing": 1}
SIZE_RANK = {"trivial": 1, "small": 2, "medium": 3, "large": 4}
DEBT_KINDS = ("cleanup", "simplify", "refactor")
CREDIT_FIELDS = ("id", "lens", "slice", "confidence", "file", "line", "title", "claim", "context", "snippet", "evidence", "sources")
STOP = set("the a an and or of to in on for is are be by with that this it as at from not no when so then than its into".split())
SAME_DEFECT = 0.3


def lens_set(text):
    return {lens.strip() for lens in re.split(r"[,/]", text) if lens.strip()}


def is_credit(entry):
    return entry.get("lenses", lens_set(str(entry.get("lens", "")))) == {"credit"}


def parse_blocks(text):
    blocks, inside, buf = [], False, []
    for line in text.splitlines():
        if not inside and re.match(r"^```\s*findings\s*$", line):
            inside, buf = True, []
            continue
        if inside and re.match(r"^```\s*$", line):
            inside = False
            blocks.append(buf)
            continue
        if inside:
            buf.append(line)
    return blocks


def value(text):
    """A field's inline text. Reviewers sometimes open a multi-line field the
    YAML way (`steps: |`); the indicator is markup, not content."""
    text = text.strip()
    return "" if re.fullmatch(r"[|>][-+]?", text) else text


def parse_entries(lines, source):
    entries, cur, key = [], None, None
    for raw in lines:
        if not raw.strip():
            continue
        match = re.match(r"^-\s+([a-z_]+):\s*(.*)$", raw)
        if match:
            if cur:
                entries.append(cur)
            cur, key = {"_source": source}, match.group(1)
            cur[key] = value(match.group(2))
            continue
        match = re.match(r"^\s{1,4}([a-z_]+):\s*(.*)$", raw)
        if match and cur is not None and match.group(1) in FIELDS:
            key = match.group(1)
            cur[key] = value(match.group(2))
            continue
        if cur is not None and key:
            if key in LIST_FIELDS and re.match(r"^\s*(\d+[.)]|-)\s+", raw):
                cur[key] = (cur[key] + "\n" + raw.strip()).strip()
            else:
                cur[key] = (cur[key] + " " + raw.strip()).strip()
    if cur:
        entries.append(cur)
    return entries


def format_entry(pairs):
    return "\n".join(("- " if i == 0 else "  ") + f"{field}: {value}" for i, (field, value) in enumerate(pairs))


def normalize_merged(text):
    """Return (header, entries) with every `- id:` entry in the file, inside
    or outside a fenced block, in id order. Entries written after the closing
    fence by an earlier hand edit are recovered here."""
    fence_start = text.find("```findings")
    header = text[:fence_start] if fence_start >= 0 else ""
    body = text[fence_start:] if fence_start >= 0 else text
    body = re.sub(r"^```[a-z]*\s*$", "", body, flags=re.M)
    chunks = [chunk.strip("\n") for chunk in re.split(r"\n(?=- id: \d+\n)", "\n" + body) if re.match(r"^- id: \d+\n", chunk.strip("\n") + "\n")]
    byid = {}
    for chunk in chunks:
        byid[int(re.match(r"^- id: (\d+)", chunk).group(1))] = chunk
    return header, dict(sorted(byid.items()))


def read_entries(path):
    with open(path, encoding="utf-8") as f:
        return normalize_merged(f.read())


def write_entries(path, header, entries):
    text = header.rstrip("\n") + "\n\n```findings\n" + "\n\n".join(entries[entry_id] for entry_id in sorted(entries)) + "\n```\n"
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def next_entry_id(entries):
    return max(entries, default=0) + 1


def one_of(value, allowed):
    value = str(value or "").lower().strip()
    return value if value in allowed else ""


def norm(entry):
    entry["file"] = re.sub(r"^\./", "", entry.get("file", "")).strip("`")
    try:
        entry["confidence"] = int(re.sub(r"\D", "", str(entry.get("confidence", "0"))) or 0)
    except ValueError:
        entry["confidence"] = 0

    def num(text):
        match = re.search(r"\d+", str(text or ""))
        return int(match.group()) if match else None

    line = entry.get("line", "")
    range_match = re.match(r"^\s*(\d+)\s*(?:-|to)\s*(\d+)", str(line))
    entry["line"] = int(range_match.group(1)) if range_match else num(line)
    entry["end_line"] = int(range_match.group(2)) if range_match else (num(entry.get("end_line")) or entry["line"])
    entry["severity"] = entry.get("severity", "minor").lower().strip()
    if entry["severity"] not in SEVERITY_RANK:
        entry["severity"] = "minor"
    entry["lenses"] = lens_set(entry.get("lens", "?"))
    entry["slices"] = {part.strip() for part in re.split(r"[,/]", entry.get("slice", "whole")) if part.strip()}
    entry["evidence_all"] = [entry.get("evidence", "")] if entry.get("evidence") else []
    entry["sources"] = [entry["_source"]]
    entry["origin"] = one_of(entry.get("origin"), ORIGIN_RANK)
    entry["fix_size"] = one_of(entry.get("fix_size"), SIZE_RANK)
    follow_up = str(entry.get("follow_up", "")).strip()
    entry["follow_up"] = "" if follow_up.lower() in ("", "none", "n/a") else follow_up
    entry["debt"] = one_of(entry.get("debt"), DEBT_KINDS)
    saves_match = re.search(r"\d+", str(entry.get("saves", "")))
    entry["saves"] = int(saves_match.group()) if saves_match and entry["debt"] else 0
    return entry


def same_lines(left, right, slack=3):
    if left["file"] != right["file"] or left["line"] is None or right["line"] is None:
        return False
    return left["line"] <= right["end_line"] + slack and right["line"] <= left["end_line"] + slack


def same_kind(left, right):
    return bool(left["debt"]) == bool(right["debt"]) and is_credit(left) == is_credit(right)


def words(text):
    return {word for word in re.findall(r"[a-z_][a-z0-9_]{2,}", text.lower()) if word not in STOP}


def jaccard(left, right):
    return len(left & right) / len(left | right) if left and right else 0.0


def same_defect(left, right):
    topic = lambda entry: words(entry.get("title") or entry.get("claim", ""))
    return jaccard(topic(left), topic(right)) >= SAME_DEFECT


def overlaps(left, right, slack=3):
    return same_lines(left, right, slack) and same_kind(left, right) and same_defect(left, right)


def new_card(entry):
    return {
        **entry,
        "lenses": set(entry["lenses"]),
        "slices": set(entry["slices"]),
        "evidence_all": list(entry["evidence_all"]),
        "sources": list(entry["sources"]),
        "_members": [entry],
    }


def merge(into, entry):
    if entry["confidence"] > into["confidence"]:
        for field in ("title", "claim", "context", "what_changed", "scenario", "steps", "impact", "uncertainty", "snippet", "fix", "debt"):
            if entry.get(field):
                into[field] = entry[field]
        into["confidence"] = entry["confidence"]
    if SEVERITY_RANK[entry["severity"]] > SEVERITY_RANK[into["severity"]]:
        into["severity"] = entry["severity"]
    into["lenses"] |= entry["lenses"]
    into["slices"] |= entry["slices"]
    into["evidence_all"] += entry["evidence_all"]
    into["sources"] += entry["sources"]
    into["line"] = min(into["line"], entry["line"])
    into["end_line"] = max(into["end_line"], entry["end_line"])
    if ORIGIN_RANK.get(entry["origin"], 0) > ORIGIN_RANK.get(into["origin"], 0):
        into["origin"] = entry["origin"]
    if SIZE_RANK.get(entry["fix_size"], 0) > SIZE_RANK.get(into["fix_size"], 0):
        into["fix_size"] = entry["fix_size"]
    into["saves"] = max(into["saves"], entry["saves"])
    into["_members"].append(entry)
    if entry["follow_up"] and entry["follow_up"] not in into["follow_up"]:
        into["follow_up"] = "; ".join(part for part in (into["follow_up"], entry["follow_up"]) if part)


def merge_all(findings):
    merged, merges_by_lens = [], defaultdict(int)
    for entry in sorted(findings, key=lambda entry: (entry["file"], entry["line"] or 0)):
        target = next((card for card in merged if any(overlaps(member, entry) for member in card["_members"])), None)
        if target:
            merge(target, entry)
            for lens in entry["lenses"]:
                merges_by_lens[lens] += 1
        else:
            merged.append(new_card(entry))
    merged.sort(key=lambda card: (-SEVERITY_RANK[card["severity"]], -card["confidence"], card["file"], card["line"] or 0))
    return merged, merges_by_lens


def render_readable(merged, title, pending, per_file):
    out = [
        f"# {title}",
        "",
        "Unverified. These are the reviewers' raw findings before the verification pass; some will be rejected or downgraded. An area with no findings may simply not have been reviewed yet.",
        "",
    ]
    if pending.strip():
        out += [f"Still to review: {pending.strip()}.", ""]
    done = len(per_file)
    out += [f"Reviewers finished: {done}. Findings: {len(merged)}.", ""]
    groups = [("Fix before merging", lambda card: card["severity"] in ("blocker", "major")), ("Worth a look", lambda card: card["severity"] == "minor")]
    for heading, pred in groups:
        items = [card for card in merged if pred(card) and not is_credit(card)]
        if not items:
            continue
        out += [f"## {heading}", ""]
        for card in items:
            loc = f"{card['file']}:{card['line']}" if card["line"] else card["file"]
            out += [f"**{card.get('claim', '').rstrip('.')}**", loc, card.get("scenario", ""), ""]
            if card.get("fix") and card["fix"].lower() != "none obvious":
                out += [f"Suggested: {card['fix']}", ""]
    out += ["Scores, lens attribution, and evidence: merged.md. Raw reviewer output: raw/.", ""]
    return "\n".join(out)


def entry_text(mid, card):
    line_range = f"{card['line']}" + (f"\n  end_line: {card['end_line']}" if card["end_line"] and card["end_line"] != card["line"] else "")
    fields = [
        ("id", mid),
        ("lens", ", ".join(sorted(card["lenses"]))),
        ("slice", ", ".join(sorted(card["slices"]))),
        ("severity", card["severity"]),
        ("confidence", card["confidence"]),
        ("file", card["file"]),
        ("line", line_range),
        ("title", card.get("title", "")),
        ("origin", card["origin"]),
        ("fix_size", card["fix_size"]),
        ("follow_up", card["follow_up"] or "none"),
    ]
    fields += ([("debt", card["debt"])] if card["debt"] else []) + ([("saves", f"~{card['saves']}")] if card["saves"] else [])
    fields += [
        ("claim", card.get("claim", "")),
        ("context", card.get("context", "") or card.get("what_changed", "")),
        ("scenario", card.get("scenario", "")),
        ("steps", card.get("steps", "").replace("\n", "\n    ")),
        ("impact", card.get("impact", "")),
        ("uncertainty", card.get("uncertainty", "")),
        ("snippet", card.get("snippet", "")),
        ("fix", card.get("fix", "")),
        ("evidence", " | ".join(card["evidence_all"])),
        ("sources", ", ".join(card["sources"])),
    ]
    if is_credit(card):
        fields = [(field, value) for field, value in fields if field in CREDIT_FIELDS]
    return format_entry(fields) + "\n"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("raw_dir")
    parser.add_argument("-o", "--out")
    parser.add_argument("--json")
    parser.add_argument("--readable")
    parser.add_argument("--title", default="Findings so far")
    parser.add_argument("--pending", default="")
    args = parser.parse_args()
    findings, per_file = [], {}
    for name in sorted(os.listdir(args.raw_dir)):
        if not name.endswith(".md"):
            continue
        text = open(os.path.join(args.raw_dir, name), encoding="utf-8").read()
        count = 0
        for block in parse_blocks(text):
            for entry in parse_entries(block, name):
                findings.append(norm(entry))
                count += 1
        per_file[name] = count
    merged, merges_by_lens = merge_all(findings)
    out = []
    out.append(
        f"# Merged findings\n\nparsed: {len(findings)} findings from {sum(1 for v in per_file.values() if v)} of {len(per_file)} files; merged into {len(merged)}\n"
    )
    out.append("per file: " + ", ".join(f"{file} {count}" for file, count in per_file.items()) + "\n")
    out.append("merges per lens: " + (", ".join(f"{lens} {count}" for lens, count in sorted(merges_by_lens.items())) or "none") + "\n")
    out.append("```findings")
    out += [entry_text(number, card) for number, card in enumerate(merged, 1)]
    out.append("```")
    text = "\n".join(out)
    if args.out:
        open(args.out, "w", encoding="utf-8").write(text)
    else:
        print(text)
    if args.readable:
        open(args.readable, "w", encoding="utf-8").write(render_readable(merged, args.title, args.pending, per_file))
    if args.json:
        json.dump(
            [{k: (sorted(v) if isinstance(v, set) else v) for k, v in card.items() if not k.startswith("_")} for card in merged], open(args.json, "w"), indent=1
        )
    print(f"parsed {len(findings)} findings from {len(per_file)} files, merged into {len(merged)}", file=sys.stderr)


if __name__ == "__main__":
    main()
