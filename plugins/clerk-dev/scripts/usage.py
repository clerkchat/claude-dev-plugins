#!/usr/bin/env python3
"""Total the real usage a review run recorded, by lens and model.

Usage: usage.py RUN_DIR [--append]

Reads the `usage:` line the orchestrator writes into each reviewer's raw file
header and each verifier's verify/<id>.md, as reported by Claude Code when the
subagent finished ("45.2k tokens", "1m 30s"). Prints a table of reviewers per
lens and model and of verifiers per model, with instance counts, tokens, and
total and median duration. With --append, also writes the table to the run's
plan.md under "## Actual usage", replacing an earlier one, so the next run of
the branch can size its plan from it. Files without a usage line are counted
as unknown. Only files written by this run count: verdicts an incremental run
carried from an earlier one keep their old timestamps and are left out, as is
anything older than the run's scope.md.
"""

import argparse, os, re, statistics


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


def table(title, rows):
    out = [f"### {title}", "", "| scope | model | instances | tokens | total time | median time | unknown |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for (scope, model), row in sorted(rows.items(), key=lambda entry: -sum(entry[1]["tokens"])):
        token_counts, durations = row["tokens"], row["secs"]
        out.append(
            f"| {scope} | {model} | {row['n']} | {fmt_t(sum(token_counts)) if token_counts else '-'} | {fmt_s(sum(durations)) if durations else '-'} | {fmt_s(statistics.median(durations)) if durations else '-'} | {row['unknown']} |"
        )
    total_tokens = sum(sum(row["tokens"]) for row in rows.values())
    out += ["", f"Total: {sum(row['n'] for row in rows.values())} instances, {fmt_t(total_tokens)} tokens.", ""]
    return out


def collect(paths, key):
    rows = {}
    for path in paths:
        text = open(path, encoding="utf-8", errors="ignore").read(800)
        scope, model = key(path, text)
        row = rows.setdefault((scope, model), {"n": 0, "tokens": [], "secs": [], "unknown": 0})
        row["n"] += 1
        token_count, duration = tokens(text), seconds(text)
        if token_count is None:
            row["unknown"] += 1
        else:
            row["tokens"].append(token_count)
        if duration is not None:
            row["secs"].append(duration)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run")
    parser.add_argument("--append", action="store_true")
    args = parser.parse_args()
    scope = os.path.join(args.run, "scope.md")
    since = os.path.getmtime(scope) if os.path.exists(scope) else 0

    def files(directory):
        directory = os.path.join(args.run, directory)
        if not os.path.isdir(directory):
            return []
        return [
            path
            for path in (os.path.join(directory, name) for name in sorted(os.listdir(directory)) if name.endswith(".md"))
            if os.path.getmtime(path) >= since
        ]

    def raw_key(path, text):
        lens = re.search(r"^# (\S+) on", text, re.M)
        model = re.search(r"model:\s*(\S+)", text)
        return (lens.group(1) if lens else os.path.basename(path)[:-3]), (model.group(1) if model else "?")

    def verify_key(_p, text):
        model = re.search(r"model:\s*(\S+)", text)
        return "verifier", (model.group(1) if model else "?")

    out = ["## Actual usage", ""]
    out += table("Reviewers", collect(files("raw"), raw_key))
    out += table("Verifiers", collect(files("verify"), verify_key))
    text = "\n".join(out).rstrip() + "\n"
    print(text, end="")
    if args.append:
        plan_path = os.path.join(args.run, "plan.md")
        old = open(plan_path, encoding="utf-8").read() if os.path.exists(plan_path) else ""
        old = re.split(r"\n## Actual usage\n", old)[0].rstrip("\n")
        open(plan_path, "w", encoding="utf-8").write(old + "\n\n" + text)


if __name__ == "__main__":
    main()
