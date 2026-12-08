#!/usr/bin/env python3
"""Total the real usage a review run recorded, by lens and model.

Usage: usage.py RUN_DIR [--append]

Reads the `usage:` line the orchestrator writes into each reviewer's raw file
header, each verifier's verify/<id>.md, and each batched verifier's
verify-batches/<n>.md header, as reported by Claude Code when the subagent
finished ("45.2k tokens", "1m 30s"). Prints a table of reviewers per lens and
model and of verifiers per model, with instance counts, tokens, and total and
median duration. A batched verifier is its own row; the findings column counts
the verify files it wrote, and for a per-finding verifier equals its
instances. With --append, also writes the table to the run's
plan.md under "## Actual usage", replacing an earlier one, so the next run of
the branch can size its plan from it. Files without a usage line are counted
as unknown. Only files written by this run count: verdicts an incremental run
carried from an earlier one keep their old timestamps and are left out, as is
anything older than the run's scope.md.
"""

import argparse, collections, os, re, statistics
import run_files as rf

BATCHED = "batched verifier"


def tokens(text):
    match = re.search(r"usage:\s*([\d.,]+)\s*([kKmM]?)\s*tokens", text)
    if not match:
        return None
    count = float(match.group(1).replace(",", ""))
    return int(count * {"k": 1e3, "m": 1e6}.get(match.group(2).lower(), 1))


def seconds(text):
    match = re.search(r"usage:[^\n]*tokens,\s*([^\n]+)", text)
    if not match:
        return None
    duration_text = match.group(1)
    parts = re.findall(r"([\d.]+)\s*(h|m|s)", duration_text)
    if not parts:
        return None
    return sum(float(amount) * {"h": 3600, "m": 60, "s": 1}[unit] for amount, unit in parts)


def fmt_t(count):
    return f"{count / 1000:,.0f}k"


def fmt_s(total_seconds):
    return f"{int(total_seconds // 60)}m {int(total_seconds % 60):02d}s"


def table(title, rows, with_findings=False):
    columns = ["scope", "model", "instances", "tokens", "total time", "median time", "unknown"]
    if with_findings:
        columns.insert(3, "findings")
    out = [f"### {title}", "", "| " + " | ".join(columns) + " |", "| " + " | ".join("---" for _ in columns) + " |"]
    for (scope, model), row in sorted(rows.items(), key=lambda entry: -sum(entry[1]["tokens"])):
        token_counts, durations = row["tokens"], row["secs"]
        findings_cell = f" {row['findings']} |" if with_findings else ""
        out.append(
            f"| {scope} | {model} | {row['n']} |{findings_cell} {fmt_t(sum(token_counts)) if token_counts else '-'} | {fmt_s(sum(durations)) if durations else '-'} | {fmt_s(statistics.median(durations)) if durations else '-'} | {row['unknown']} |"
        )
    total_tokens = sum(sum(row["tokens"]) for row in rows.values())
    out += ["", f"Total: {sum(row['n'] for row in rows.values())} instances, {fmt_t(total_tokens)} tokens.", ""]
    return out


def read_head(path):
    with open(path, encoding="utf-8", errors="ignore") as f:
        return f.read(800)


def read_whole(path):
    with open(path, encoding="utf-8", errors="ignore") as f:
        return f.read()


def read_batch_header(path):
    return rf.split_batch(read_whole(path))[0]


def new_row():
    return {"n": 0, "findings": 0, "tokens": [], "secs": [], "unknown": 0}


def collect(paths, key, read=read_head):
    rows = {}
    for path in paths:
        text = read(path)
        scope, model = key(path, text)
        row = rows.setdefault((scope, model), new_row())
        row["n"] += 1
        row["findings"] += 1
        token_count, duration = tokens(text), seconds(text)
        if token_count is None:
            row["unknown"] += 1
        else:
            row["tokens"].append(token_count)
        if duration is not None:
            row["secs"].append(duration)
    return rows


def recent(paths, since):
    return [path for path in paths if os.path.getmtime(path) >= since]


def model_of(line):
    return line.model or "?"


def raw_key(path, text):
    lens = re.search(r"^# (\S+) on", text, re.M)
    return (lens.group(1) if lens else os.path.basename(path)[:-3]), model_of(rf.model_line(text))


def verify_key(_path, text):
    return "verifier", model_of(rf.model_line(text))


def batch_key(_path, text):
    return BATCHED, model_of(rf.model_line(text))


def reviewer_rows(run, since):
    directory = os.path.join(run, "raw")
    names = sorted(os.listdir(directory)) if os.path.isdir(directory) else []
    return collect(recent((os.path.join(directory, name) for name in names if name.endswith(".md")), since), raw_key)


def verifier_rows(run, since):
    model_lines = {path: rf.model_line(read_whole(path)) for path in recent(rf.numbered_paths(rf.verify_dir(run)), since)}
    rows = collect([path for path, line in model_lines.items() if not line.batch], verify_key, read_whole)
    batch_rows = collect(recent(rf.batch_paths(run), since), batch_key, read_batch_header)
    batched_findings = collections.Counter(model_of(line) for line in model_lines.values() if line.batch)
    for (_, model), row in batch_rows.items():
        row["findings"] = batched_findings[model]
    return {**rows, **batch_rows}


def append_to_plan(run, text):
    plan_path = os.path.join(run, "plan.md")
    earlier = ""
    if os.path.exists(plan_path):
        with open(plan_path, encoding="utf-8") as f:
            earlier = f.read()
    earlier = re.split(r"\n## Actual usage\n", earlier)[0].rstrip("\n")
    with open(plan_path, "w", encoding="utf-8") as f:
        f.write(earlier + "\n\n" + text)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run")
    parser.add_argument("--append", action="store_true")
    args = parser.parse_args()
    scope = os.path.join(args.run, "scope.md")
    since = os.path.getmtime(scope) if os.path.exists(scope) else 0

    out = ["## Actual usage", ""]
    out += table("Reviewers", reviewer_rows(args.run, since))
    out += table("Verifiers", verifier_rows(args.run, since), with_findings=True)
    text = "\n".join(out).rstrip() + "\n"
    print(text, end="")
    if args.append:
        append_to_plan(args.run, text)


if __name__ == "__main__":
    main()
