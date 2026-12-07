#!/usr/bin/env python3
"""Write RUN/final-review-report.md, the verdict of a final pass.

Usage:
  final-report.py RUN [--routing routing.md]
      One repository's final pass.
  final-report.py RUN --child NAME=CHILD_RUN [...] [--routing routing.md]
      A feature's final pass: RUN is the feature run (the cross-repository
      check), each CHILD_RUN a repository's final run, whose own
      final-review-report.md is written first if missing.

The first line is the verdict. A pass passes when nothing new meets the
final bar, no fixed finding was reopened, and no finding in Fix before
merging is still open; a feature passes when every repository and the
cross-repository check pass. Findings themselves stay in report.md, where
triage works on them; this file names them by their short id among the
feature's ids, with the line of their card's heading in report.md.
Then: what was checked (the eleven bar categories, each with what was found
there, and the lenses that ran or did not), the earlier findings' state, what
was raised below the bar (final/below.md), and the run's summary.md.

Reads: target.txt, numbers.tsv, status.tsv, instructions.tsv, merged.md,
reconcile/appended.tsv and appended-map.tsv and append-judged.tsv,
final/verify/<new id>.md (the `bar:` line), final/below.md, raw/, report.md,
summary.md.
"""

import argparse, datetime, os, re
from collections import namedtuple
from records import ROUTING, load_script, phrases, plural, read_plain_names, report_shortener
import paths
import run_files as rf

stale_findings_script = load_script("stale-findings.py")

CATEGORIES = [
    ("correctness", "Breaking correctness", "crashes on common paths, silently wrong results, data loss"),
    ("security", "Security", "auth bypass, injection, secret exposure, sandbox escape"),
    ("performance", "Performance or scaling", "unbounded queries, N+1 on hot paths, missing indexes"),
    ("tenant", "Tenant isolation", "reads or writes that can cross tenants"),
    ("side effect", "Real-world side effects", "messages, calls, or charges from paths users think are safe"),
    ("rollout", "Rollout and rollback", "deploy order, migration locks, in-flight jobs"),
    ("client", "Breaking deployed clients", "contract changes that break a deployed client"),
    ("cost", "Cost runaway", "unbounded LLM loops, retry storms"),
    ("concurrency", "Concurrency corruption", "lost updates, duplicate sends or charges"),
    ("privacy", "Privacy and compliance", "personal data in logs or third parties, opt-out and consent"),
    ("silent", "Silent failure of something new", "new failure paths invisible in production"),
]
FINAL_LENSES = [
    "security",
    "tenancy",
    "data-privacy",
    "side-effects",
    "rollout",
    "sql",
    "scaling",
    "capacity",
    "concurrency",
    "contracts",
    "error-handling",
    "llm-agent",
    "completeness",
]
PASSED = "PASSED"
BELOW_LENSES = ["design", "naming-concepts", "user-facing-text", "tests", "performance", "observability-cost", "spec-conformance", "credit"]


def read(path):
    return open(path, encoding="utf-8").read() if os.path.exists(path) else ""


def category_of(text):
    lowered = text.lower()
    for key, name, _ in CATEGORIES:
        if key in lowered or name.lower() in lowered:
            return name
    return ""


def ref(cards, shown, mid, title):
    line = cards.get(mid)
    return f"{shown}. {title} (`report.md:{line}`)" if line else f"{shown}. {title}"


Held = namedtuple("Held", "shown mid title category", defaults=[""])
Analysis = namedtuple("Analysis", "when kept reopened open_fix counts below lenses passed target")


def bar_of(run, mid, new_id):
    for path in (os.path.join(run, "final", "verify", f"{new_id}.md"), os.path.join(run, "verify", f"{mid}.md")):
        match = re.search(r"^bar:\s*(.*)$", read(path), re.M)
        if match:
            return match.group(1)
    return ""


def held_findings(run, findings, status, instr, finding_of):
    short = report_shortener(paths.run_worktree(run), finding_of.values())
    shown = {mid: short(finding) for mid, finding in finding_of.items()}
    sections = rf.read_sections(run)
    credits = rf.credit_ids(rf.read_findings(run))
    appended = rf.read_appended(run)
    new_of = {mid: new for new, mid in rf.read_appended_map(run).items()}
    judged = [row for row in rf.read_rows(rf.reconcile_path(run, "append-judged.tsv")) if len(row) > 2]
    title = lambda mid: re.sub(r"\s+", " ", str(findings.get(mid, {}).get("title", ""))).strip() or f"merged {mid}"
    held = lambda mid, category="": Held(shown[mid], mid, title(mid), category)

    kept = []
    for mid in rf.in_number_order(appended, finding_of):
        if mid not in finding_of or mid in credits:
            continue
        category = category_of(bar_of(run, mid, new_of.get(mid, ""))) or category_of(str(findings.get(mid, {}).get("context", "")))
        kept.append(held(mid, category or "category not stated"))
    regressed = dict.fromkeys(int(row[1]) for row in judged if row[2] == "regressed" and row[1].isdigit())
    reopened = [held(mid) for mid in rf.in_number_order(regressed, finding_of) if mid in finding_of and rf.status_of(status, mid) != "fixed"]
    open_fix = [
        held(mid) for mid in stale_findings_script.open_findings(findings, status, instr, finding_of) if sections.get(mid) == "fix" and mid not in appended
    ]
    return kept, reopened, open_fix


def earlier_counts(findings, status, instr, finding_of):
    counts = {}
    for mid in findings:
        if mid not in finding_of:
            continue
        finding_status = rf.status_of(status, mid)
        key = (
            finding_status
            if finding_status != "open"
            else {"defer": "deferred", "ignore": "declined"}.get(stale_findings_script.plain_choice(instr, mid), "open")
        )
        counts[key] = counts.get(key, 0) + 1
    return counts


def lenses_that_ran(run):
    raw = os.path.join(run, "raw")
    return sorted({re.sub(r"(-part\d+|-\d+)$", "", os.path.splitext(filename)[0]) for filename in os.listdir(raw)}) if os.path.isdir(raw) else []


def analyze(run):
    findings = stale_findings_script.load_findings(run)
    status, instr, finding_of = stale_findings_script.state(run)
    kept, reopened, open_fix = held_findings(run, findings, status, instr, finding_of)
    below = re.findall(r"^\s*title:\s*(.+)$", read(os.path.join(run, "final", "below.md")), re.M)
    report_path = os.path.join(run, "report.md")
    when = datetime.date.fromtimestamp(os.path.getmtime(report_path)).isoformat() if os.path.exists(report_path) else datetime.date.today().isoformat()
    return Analysis(
        when=when,
        kept=kept,
        reopened=reopened,
        open_fix=open_fix,
        counts=earlier_counts(findings, status, instr, finding_of),
        below=below,
        lenses=lenses_that_ran(run),
        passed=not kept and not reopened and not open_fix,
        target=rf.read_target(run),
    )


def verdict_line(analysis):
    if analysis.passed:
        return PASSED
    parts = []
    if analysis.kept:
        parts.append(f"{plural(analysis.kept, 'new finding')} would hold the merge")
    if analysis.reopened:
        parts.append(f"{plural(analysis.reopened, 'fixed finding')} reopened")
    if analysis.open_fix:
        parts.append(f"{len(analysis.open_fix)} still open in Fix before merging")
    return "NOT PASSED: " + "; ".join(parts)


def body(run, analysis, names, heading="##"):
    out = []
    if not analysis.passed:
        cards = rf.card_headings(read(os.path.join(run, "report.md")).splitlines())
        out += [f"{heading} What holds the merge", ""]
        for held in analysis.kept:
            out.append(f"- New, {held.category}: " + ref(cards, held.shown, held.mid, held.title))
        for held in analysis.reopened:
            out.append("- Reopened: " + ref(cards, held.shown, held.mid, held.title))
        for held in analysis.open_fix:
            out.append("- Still open: " + ref(cards, held.shown, held.mid, held.title))
        out += ["", "Triage these in `report.md` as usual" + ("; the new ones carry `[new]` until marked." if analysis.kept else "."), ""]
    out += [
        f"{heading} What was checked",
        "",
        "Every lens read the whole branch fresh and reported only what a senior reviewer would hold the merge for, with a concrete path to it in production:",
        "",
    ]
    found = {}
    for held in analysis.kept:
        found.setdefault(held.category, []).append(held.shown)
    for _, name, desc in CATEGORIES:
        listed = found.get(name)
        out.append(f"- {name} ({desc}): " + (rf.findings_word(listed) if listed else "nothing found"))
    other = [category for category in found if category not in {category_name for _, category_name, _ in CATEGORIES}]
    for category in other:
        out.append(f"- {category}: {rf.findings_word(found[category])}")
    if analysis.lenses:
        out += ["", "Lenses that ran: " + phrases(names, analysis.lenses) + "."]
        skipped = [lens for lens in FINAL_LENSES if lens not in analysis.lenses and lens != "cross-repo"]
        if skipped and "cross-repo" not in analysis.lenses:
            out.append("Not routed (no matching files): " + phrases(names, skipped) + ".")
        if "cross-repo" not in analysis.lenses:
            out.append("Left out by design, below the final bar: " + phrases(names, BELOW_LENSES) + ".")
    counts = analysis.counts
    if counts:
        order = ["fixed", "wont-fix", "deferred", "declined", "in-progress", "open"]
        label = {"wont-fix": "won't fix", "in-progress": "fix in progress"}
        out += [
            "",
            f"{heading} Earlier findings",
            "",
            ", ".join(f"{counts[status]} {label.get(status, status)}" for status in order if counts.get(status)) + ".",
        ]
    out += ["", f"{heading} Below the bar", ""]
    if analysis.below:
        out += [f"{len(analysis.below)} raised and set aside, kept in `final/below.md`:", ""] + [f"- {title.strip()}" for title in analysis.below]
    else:
        out.append("Nothing raised below the bar.")
    summary = read(os.path.join(run, "summary.md")).strip()
    if summary:
        out += ["", f"{heading} Summary", "", summary]
    return out


def scope_line(analysis):
    target = analysis.target
    if target.target != "feature" and target.head:
        return f"Whole branch `{target.base[:9]}...{target.head[:9]}`, read fresh on {analysis.when}."
    return ""


def heading(verdict):
    return f"# Final review: {verdict}"


def write(run, lines):
    path = rf.final_report_path(run)
    open(path, "w", encoding="utf-8").write("\n".join(lines).rstrip() + "\n")
    return path


def stands(run):
    """Whether run's final pass passed and no review has been run on it since."""
    report = rf.final_report_path(run)
    if not os.path.exists(report):
        return False
    with open(report, encoding="utf-8") as f:
        passed = f.readline().strip() == heading(PASSED)
    return passed and os.path.getmtime(report) >= os.path.getmtime(rf.target_path(run))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run")
    parser.add_argument("--child", action="append", default=[], metavar="NAME=CHILD_RUN")
    parser.add_argument("--routing", default=ROUTING)
    args = parser.parse_args()
    names = read_plain_names(args.routing)
    run = os.path.realpath(args.run)
    res = analyze(run)
    if not args.child:
        path = write(run, [heading(verdict_line(res)), "", scope_line(res), ""] + body(run, res, names))
        print(f"{verdict_line(res)}: {path}")
        return
    kids, all_pass = [], res.passed
    for spec_ in args.child:
        name, _, crun = spec_.partition("=")
        crun = os.path.realpath(crun)
        cres = analyze(crun)
        write(crun, [heading(verdict_line(cres)), "", scope_line(cres), ""] + body(crun, cres, names))
        all_pass = all_pass and cres.passed
        kids.append((name, crun, cres))
    head = PASSED if all_pass else "NOT PASSED"
    out = [f"# Final review of the feature: {head}", "", "| Repository | Verdict | Report |", "| --- | --- | --- |"]
    for name, crun, cres in kids:
        out.append(f"| {name} | {verdict_line(cres)} | `{rf.final_report_path(crun)}` |")
    out.append(f"| cross-repository check | {verdict_line(res)} | below |")
    out += ["", "Each repository's file lists what was checked there; findings are triaged in that repository's `report.md`.", ""]
    out += body(run, res, names)
    path = write(run, out)
    print(f"{head}: {path}")


if __name__ == "__main__":
    main()
