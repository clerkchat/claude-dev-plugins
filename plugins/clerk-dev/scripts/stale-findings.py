#!/usr/bin/env python3
"""Find open review findings whose code moved after the review.

A review run judges the code at the HEAD recorded in RUN/target.txt. Commits
made since then (follow-ups, the user's own edits) can resolve a finding or
change what its fix should be. This script finds the candidates cheaply, by
file: an open finding is a candidate when a commit since the review touched
its file, leaving out commits recorded as the fix of any finding (in
RUN/status.tsv, RUN/commits.tsv, or RUN/resolution/). Commits are followed along the first parent, so a merge from
the main branch counts as one commit. It reads no diff content; judging the candidates is the
caller's job.

Usage:
  stale-findings.py RUN [--repo .] [--queued]
      Candidates, as TSV: number, merged_id, instruction, file, commits
      (short shas, oldest first), labels (follow-up ids those commits closed).
      --queued keeps only findings marked fix, noted, or discuss.
  stale-findings.py RUN --open-in FILE [FILE ...]
      Open findings that point at any of the given files, as TSV: number,
      merged_id, instruction, file, line, claim. For a builder that wants to
      know which findings sit in the code it is about to change.
  stale-findings.py RUN --delta [--repo .]
      Every commit since the review, first parent, oldest first, as TSV:
      sha, kind, files (comma-separated), subject. Kind is follow-up, fix,
      narrow (read by a narrow review), merge, format (layout only), or
      unreviewed. Only the unreviewed ones are new to every review; an
      incremental review reads those, and the fixes wait for the final pass.
  stale-findings.py RUN --record ID=VERDICT[:NOTE] [...] --through SHA
      Remember a judgment (still, resolved, or changed) in RUN/stale.tsv, so
      the commits up to SHA are not offered for that finding again. ID is a
      finding number, or #<merged id>.

Open means a status other than fixed, wont-fix, or deferred, and an
instruction other than defer or ignore.
"""
import argparse, datetime, os, re, subprocess, sys
from records import load_script
import paths
import run_files as rf

CLOSED_CHOICE = {"defer", "ignore"}
QUEUED_CHOICE = {"fix", "noted", "discuss"}
VERDICTS = {"still", "resolved", "changed"}

def git(repo, *args, check=True):
    result = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)
    if check and result.returncode != 0:
        sys.exit(f"git {' '.join(args)}: {result.stderr.strip()}")
    return result.stdout.strip() if result.returncode == 0 else ""

def load_findings(run):
    return {rf.entry_id(entry): entry for entry in rf.raw_entries(rf.merged_path(run)) if rf.entry_id(entry) is not None and not rf.mf.is_credit(entry)}

def state(run):
    status = rf.read_status(run)
    instr = {mid: instruction["choice"] for mid, instruction in rf.read_instructions(run).items()}
    numbers = {mid: str(number) for mid, number in rf.read_numbers(run).items()}
    return status, instr, numbers

def plain_choice(instr, mid):
    return re.sub(r"\(.*\)$", "", instr.get(mid, ""))

def is_open(mid, status, instr):
    return rf.status_of(status, mid) not in rf.CLOSED_STATUSES and plain_choice(instr, mid) not in CLOSED_CHOICE

def open_findings(findings, status, instr, numbers):
    """Merged ids of the numbered findings that are still open, in findings order."""
    return [mid for mid in findings if mid in numbers and is_open(mid, status, instr)]

def open_by_number(findings, status, instr, numbers):
    return sorted(open_findings(findings, status, instr, numbers), key=lambda mid: int(numbers[mid]))

def open_count(run):
    return len(open_findings(load_findings(run), *state(run)))

def unmarked_findings(findings, status, instr, numbers, sections):
    """Merged ids of open, numbered findings with no choice yet, in a report section to triage."""
    return [mid for mid in open_findings(findings, status, instr, numbers)
            if not plain_choice(instr, mid) and sections.get(mid) in rf.TRIAGE_SECTIONS]

def unmarked(run):
    return unmarked_findings(load_findings(run), *state(run), rf.read_sections(run))

def fix_commits(repo, status, run=None):
    """Every commit made to fix a finding. status.tsv keeps one ref per
    finding, so a fix that took two commits (a second attempt after a partial
    recheck) is only complete from RUN/commits.tsv, which keeps every commit
    a status ever named, and RUN/resolution/, which names each attempt."""
    text = [row["ref"] for row in status.values()]
    if run:
        text += [commit_row[1] for commit_row in rf.read_rows(rf.commits_path(run)) if len(commit_row) > 1]
        rdir = os.path.join(run, "resolution")
        for name in sorted(os.listdir(rdir)) if os.path.isdir(rdir) else []:
            text.append(open(os.path.join(rdir, name), encoding="utf-8").read())
    return set(rf.commits_named(repo, "\n".join(text)))

def followup_labels(repo):
    """Commits that closed a follow-up, by full sha, to its id."""
    backlog_script = load_script("backlog.py")
    reader = backlog_script.Reader(repo)
    followups = [item for item in reader.items(reader.own) if item.get("kind") == backlog_script.FOLLOWUP]
    labels = {}
    for item in followups:
        match = re.search(r"\bin ([0-9a-f]{7,40})\b", item.get("outcome", ""))
        if not match: continue
        full = git(repo, "rev-parse", "--verify", "-q", match.group(1) + "^{commit}", check=False)
        if full: labels[full] = item["qualified"]
    return labels

def narrow_covered(repo):
    """Commits read by narrow reviews of this branch."""
    covered = set()
    root = paths.runs_dir(repo)
    for run_name in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        narrow_path = os.path.join(root, run_name, "narrow.txt")
        if run_name.endswith("-feature") or not os.path.exists(narrow_path): continue
        lines = open(narrow_path).read().splitlines()
        if len(lines) < 3: continue
        base, head = lines[1].strip(), lines[2].split()[0].strip()
        if base == "HEAD" or not head: continue
        covered.update(git(repo, "rev-list", f"{base}..{head}", check=False).splitlines())
    return covered

def format_only(repo, sha):
    """True when a commit changes layout only: with whitespace and the
    trailing commas a formatter adds or drops removed, each file's removed
    lines read the same as its added lines."""
    diff = git(repo, "show", "--format=", "--unified=0", "--no-color", sha, check=False)
    if not diff: return False
    files, cur = {}, None
    for line in diff.splitlines():
        if line.startswith("diff --git"): cur = files.setdefault(line, [[], []]); continue
        if cur is None or line.startswith(("---", "+++")): continue
        if line.startswith("-"): cur[0].append(line[1:])
        elif line.startswith("+"): cur[1].append(line[1:])
    norm = lambda lines: re.sub(r",(?=[)\]}])", "", re.sub(r"\s+", "", "".join(lines)))
    return bool(files) and all(norm(old) == norm(new) for old, new in files.values())

def classify_since(repo, run, reviewed, head):
    """Each first-parent commit in reviewed..head, oldest first, as (sha,
    kind, subject). Follow-up and fix commits were read by the builder and a
    recheck, narrow ones by a narrow review; merges bring in the main
    branch. What is left is unreviewed."""
    status, _, _ = state(run)
    fixes = fix_commits(repo, status, run)
    fups = set(followup_labels(repo))
    narrow = narrow_covered(repo)
    out = []
    log = git(repo, "log", "--first-parent", "--reverse", "--format=%H%x09%P%x09%s", f"{reviewed}..{head}", check=False)
    for line in log.splitlines():
        sha, parents, subj = (line.split("\t") + ["", ""])[:3]
        if sha in fups: kind = "follow-up"
        elif sha in fixes: kind = "fix"
        elif sha in narrow: kind = "narrow"
        elif len(parents.split()) > 1: kind = "merge"
        elif format_only(repo, sha): kind = "format"
        else: kind = "unreviewed"
        out.append((sha, kind, subj))
    return out

def reviewed_since(run, repo, advice=""):
    reviewed = rf.reviewed_head(run) or sys.exit("target.txt has no HEAD line")
    head = git(repo, "rev-parse", "HEAD")
    if subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", reviewed, head]).returncode != 0:
        sys.exit(f"the reviewed commit {reviewed[:9]} is not an ancestor of HEAD (rebased?){advice}")
    return reviewed, head

def cmd_delta(args, run, repo):
    reviewed, head = reviewed_since(run, repo)
    rows = classify_since(repo, run, reviewed, head)
    print("sha\tkind\tfiles\tsubject")
    for sha, kind, subj in rows:
        files = git(repo, "show", "--format=", "--name-only", "-m", "--first-parent", sha, check=False).split()
        print(f"{sha}\t{kind}\t{','.join(dict.fromkeys(files))}\t{subj}")
    kinds = [commit_kind for _, commit_kind, _ in rows]
    print(f"{len(rows)} commits since {reviewed[:9]}: " + ", ".join(f"{kinds.count(commit_kind)} {commit_kind}" for commit_kind in dict.fromkeys(kinds)), file=sys.stderr)

STALE_FIELDS = ("through", "verdict", "note", "date")

def stale_path(run):
    return os.path.join(run, "stale.tsv")

def through_map(run):
    return {mid: row["through"] for mid, row in rf.read_keyed(stale_path(run), STALE_FIELDS).items() if row["through"]}

def candidates(run, repo, queued=False):
    """(reviewed commit, rows): one row per open finding whose file a commit
    since the review touched, as (number, merged_id, instruction, file,
    commits, follow-up labels). Exits when the reviewed commit is not an
    ancestor of HEAD."""
    findings = load_findings(run)
    status, instr, numbers = state(run)
    reviewed, head = reviewed_since(run, repo, "; compare by hand or re-review")
    skip = fix_commits(repo, status, run)
    labels = followup_labels(repo)
    through = through_map(run)
    rows = []
    for mid in open_by_number(findings, status, instr, numbers):
        choice = instr.get(mid, "")
        if queued and plain_choice(instr, mid) not in QUEUED_CHOICE: continue
        file = str(findings[mid].get("file", "")).strip()
        if not file: continue
        start = reviewed
        if mid in through and subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", reviewed, through[mid]]).returncode == 0:
            start = through[mid]
        log = git(repo, "log", "--first-parent", "--reverse", "--format=%H", f"{start}..{head}", "--", file, check=False)
        commits = [commit for commit in log.splitlines() if commit and commit not in skip]
        if not commits: continue
        tags = sorted({labels[commit] for commit in commits if commit in labels})
        rows.append((numbers[mid], str(mid), choice or "-", file, ",".join(commit[:9] for commit in commits), ",".join(tags) or "-"))
    return reviewed, rows

def cmd_candidates(args, run, repo):
    reviewed, rows = candidates(run, repo, args.queued)
    print("number\tmerged_id\tinstruction\tfile\tcommits\tlabels")
    for row in rows: print("\t".join(row))
    print(f"{len(rows)} open findings with code changed since {reviewed[:9]}", file=sys.stderr)

def cmd_open_in(args, run, repo):
    findings = load_findings(run)
    status, instr, numbers = state(run)
    wanted = {os.path.normpath(path) for path in args.open_in}
    print("number\tmerged_id\tinstruction\tfile\tline\tclaim")
    for mid in open_by_number(findings, status, instr, numbers):
        entry = findings[mid]
        file = os.path.normpath(str(entry.get("file", "")).strip() or ".")
        if file not in wanted: continue
        claim = re.sub(r"\s+", " ", str(entry.get("claim", "")))[:200]
        print("\t".join([numbers[mid], str(mid), instr.get(mid, "") or "-", file, str(entry.get("line", "")), claim]))

def cmd_record(args, run, repo):
    if not args.through: sys.exit("--record needs --through <sha>")
    numbers = rf.read_numbers(run)
    sha = git(repo, "rev-parse", args.through)
    path = stale_path(run)
    rows = rf.read_keyed(path, STALE_FIELDS)
    today = datetime.date.today().isoformat()
    for spec in args.record:
        match = re.match(r"^(#?\d+)=([a-z]+)(?::(.*))?$", spec.strip())
        if not match or match.group(2) not in VERDICTS:
            sys.exit(f"bad --record {spec!r}; use N=still, N=resolved:<note>, N=changed:<note>")
        mid = rf.finding_id(match.group(1), numbers)
        rows[mid] = dict(through=sha, verdict=match.group(2), note=match.group(3) or "", date=today)
    rf.write_keyed(path, STALE_FIELDS, rows)
    print(f"recorded {len(args.record)} in {path}")

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run"); parser.add_argument("--repo", default=".")
    parser.add_argument("--queued", action="store_true")
    parser.add_argument("--open-in", nargs="+", metavar="FILE")
    parser.add_argument("--record", action="append", default=[], metavar="ID=VERDICT[:NOTE]")
    parser.add_argument("--through", metavar="SHA")
    parser.add_argument("--delta", action="store_true")
    args = parser.parse_args()
    run, repo = os.path.realpath(args.run), args.repo
    if args.record: cmd_record(args, run, repo)
    elif args.open_in: cmd_open_in(args, run, repo)
    elif args.delta: cmd_delta(args, run, repo)
    else: cmd_candidates(args, run, repo)

if __name__ == "__main__":
    main()
