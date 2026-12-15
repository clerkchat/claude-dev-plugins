#!/usr/bin/env python3
"""Measure a unified diff per file and decide exclusions.

Usage: measure-patch.py PATCH [--exclude GLOB ...] [--tsv files.tsv] [--md scope-table.md]

For each file in the patch: bytes of its hunks, added and removed lines, an
estimated token count (bytes / 4), and an exclusion reason when one applies.
Default exclusions: lockfiles, build output, generated and minified files,
snapshots, files over 10,000 bytes averaging more than 300 bytes per changed
line, and data files (json, csv, yaml, yml, sql, txt, tsv, ndjson) over 500
changed lines or 40,000 bytes. Extra globs come from --exclude and match the
full repo-relative path (fnmatch, so ** behaves like *).
"""

import argparse, fnmatch, re
from atomic_files import write_text
from markdown_text import table

DEFAULT_GLOBS = [
    "**/*.lock",
    "*.lock",
    "**/*-lock.json",
    "*-lock.json",
    "**/yarn.lock",
    "yarn.lock",
    "**/dist/**",
    "dist/**",
    "**/build/**",
    "build/**",
    "**/*.generated.*",
    "*.generated.*",
    "**/__snapshots__/**",
    "**/*.snap",
    "*.snap",
    "**/*.min.*",
    "*.min.*",
]
DATA_EXT = (".json", ".csv", ".yaml", ".yml", ".sql", ".txt", ".tsv", ".ndjson")


def measure_lines(lines):
    files, cur = [], None
    for line in lines:
        match = re.match(r"^diff --git a/(.*?) b/(.*)$", line)
        if match:
            cur = {"file": match.group(2).strip(), "bytes": 0, "added": 0, "removed": 0}
            files.append(cur)
            continue
        if cur is None:
            continue
        cur["bytes"] += len(line.encode("utf-8"))
        if line.startswith("+") and not line.startswith("+++"):
            cur["added"] += 1
        elif line.startswith("-") and not line.startswith("---"):
            cur["removed"] += 1
    return files


def measure(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return measure_lines(f)


def measure_diff(text):
    return measure_lines(text.splitlines(keepends=True))


def reason(file, globs):
    path = file["file"]
    for glob in globs:
        if fnmatch.fnmatch(path, glob):
            return f"glob {glob}"
    changed = file["added"] + file["removed"]
    if file["bytes"] > 10000 and changed and file["bytes"] / changed > 300:
        return "generated or minified (bytes per line)"
    if path.lower().endswith(DATA_EXT) and (changed > 500 or file["bytes"] > 40000):
        return "data file over size limit"
    return ""


def estimate_tokens(nbytes):
    return nbytes // 4


def classify(files, globs):
    """Give each file its token estimate and exclusion reason; returns (included, excluded)."""
    for file in files:
        file["tokens"] = estimate_tokens(file["bytes"])
        file["excluded"] = reason(file, globs)
    return [file for file in files if not file["excluded"]], [file for file in files if file["excluded"]]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("patch")
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--tsv")
    parser.add_argument("--md")
    args = parser.parse_args()
    globs = DEFAULT_GLOBS + args.exclude
    files = measure(args.patch)
    included, excluded = classify(files, globs)
    rows = ["file\tbytes\tadded\tremoved\ttokens\texcluded"] + [
        f"{file['file']}\t{file['bytes']}\t{file['added']}\t{file['removed']}\t{file['tokens']}\t{file['excluded']}"
        for file in sorted(files, key=lambda file: -file["tokens"])
    ]
    if args.tsv:
        write_text(args.tsv, "\n".join(rows) + "\n")
    report_lines = [
        f"files: {len(files)}, included: {len(included)} (~{sum(file['tokens'] for file in included):,} tokens), excluded: {len(excluded)} (~{sum(file['tokens'] for file in excluded):,} tokens)",
        "",
        "## Excluded",
        *table(
            ["file", "tokens", "lines", "reason"],
            [
                [file["file"], f"{file['tokens']:,}", f"+{file['added']} -{file['removed']}", file["excluded"]]
                for file in sorted(excluded, key=lambda file: -file["tokens"])
            ]
            or [["none", "", "", ""]],
        ),
        "",
        "## Included",
        *table(
            ["file", "tokens", "lines"],
            [[file["file"], f"{file['tokens']:,}", f"+{file['added']} -{file['removed']}"] for file in sorted(included, key=lambda file: -file["tokens"])],
        ),
    ]
    text = "\n".join(report_lines)
    if args.md:
        write_text(args.md, text + "\n")
    print(report_lines[0])
    if not args.tsv and not args.md:
        print(text)


if __name__ == "__main__":
    main()
