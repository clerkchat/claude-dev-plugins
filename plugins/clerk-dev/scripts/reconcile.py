#!/usr/bin/env python3
"""Match a review run's merged findings against a previous run's.

Usage:
  reconcile.py PREV_RUN CUR_RUN                 # propose matches
  reconcile.py PREV_RUN CUR_RUN --judged FILE   # apply judge decisions, finalize
  reconcile.py PREV_RUN CUR_RUN --seed          # carry statuses, resolutions, and posted findings
  reconcile.py --append NEW_MERGED CUR_RUN [--judged FILE]  # fold in delta findings
  reconcile.py PREV_RUN CUR_RUN --append NEW_MERGED [--judged FILE]  # fold in rechecked findings

Reviewers never see this; it runs after merge. Matching is mechanical first:
same file and either lines within 15 of each other or claim text overlap of
at least 0.5 is a match; weaker overlaps (0.25 to 0.5 in the same file, or at
least 0.6 across files) become candidates for a judge to decide.

Writes CUR_RUN/reconcile/:
  matches.tsv     cur_id, prev_id, how, prev_finding, prev_status, prev_ref, cause
  candidates.tsv  cur_id, prev_id, score (only before --judged)
  unmatched.tsv   prev findings with no match: prev_id, prev_finding,
                  prev_status, prev_ref, file:line, title
  previous.txt    the previous run's label
prev_finding is the previous run's finding id, empty when it had no row there.
--judged FILE takes lines "cur_id<TAB>prev_id<TAB>same|different" and moves
"same" pairs into matches.tsv.
--append (incremental runs after carry.py, and recheck findings): two
phases, see append_mode. Phase 2 also writes reconcile/appended-map.tsv
(new_id in NEW_MERGED, merged_id it was given). Nothing is folded or reopened without a judged
verdict; the mechanical match only proposes candidates.
With PREV_RUN, --append takes NEW_MERGED as earlier findings a recheck
reopened, each under its id in PREV_RUN: every one it appends gets a
matches.tsv row (how = recheck) and its posted files, as --seed copies them.
Use --append for every finding added to a run after the merge step (a
recheck's new findings too), never a hand edit: it keeps every entry inside
the findings block, picks ids after the highest one in the file, and repairs
entries an earlier edit left outside the block.
--seed writes CUR_RUN/status.tsv rows for matches whose previous status was
in-progress, wont-fix, or deferred (open needs no row) (a previous "fixed" that is found
again is reopened, so it is not carried), and copies previous resolution
text into CUR_RUN/resolution/ prefixed with the previous run's label. It also
copies each matched finding's posted.tsv row, posted/keep.tsv row, posted
text (posted/<id>.md), and closing reply (posted/close-<id>.md) under its new
id, unless the current run already has a posted.tsv row for it, and only across
a judged match, a recheck, or a line match whose wording overlaps by at least
0.5; it names the posted findings a looser match left behind. It copies the
text kept from each review still pending (posted/pending-<review id>.md) as
it is, and that of a submitted one (posted/submitted-<review id>.md, or
earlier-<review id>.md from a run before) as earlier-<review id>.md, which
still marks the review as the user's but not as this run's, so a re-review
after a submit opens a new review. When a previous
finding posted as a thread on GitHub matched nothing, it prints "N posted
findings not found again (...)": those threads come in as pull request
comments on the next pr-comments.py fetch.
"""

import argparse, functools, os, re, shutil, sys
from atomic_files import read_text, write_text
from collections import namedtuple
from loading import load_script
import run_files as rf

mf = load_script("merge-findings.py")


def load(run):
    titles, overrides = rf.read_titles(run), rf.read_overrides(run)
    out = {entry["id"]: entry for entry in rf.read_merged(rf.merged_path(run))}
    for mid, entry in out.items():
        title = overrides.get(mid, {}).get("title") or entry.get("title") or titles.get(mid)
        if title:
            entry["title"] = title
    return out


def words(entry):
    return mf.words(entry.get("title", "") + " " + entry.get("claim", ""))


def comparable(left, right):
    return mf.is_credit(left) == mf.is_credit(right)


TEXT_MATCH = 0.5

VERDICTS = ("duplicate", "regressed", "stale", "different")
APPEND_CANDIDATE_HEADER = ("new_id", "carried_id", "carried_status", "recheck")
CANDIDATE_HEADER = ("cur_id", "prev_id", "score")


def _cause(new_entry):
    claim = re.split(r"(?<=[.!?])\s", str(new_entry["_raw"].get("claim", "")).strip())[0]
    return f"{new_entry['_raw'].get('lens', '')}|{new_entry['file']}:{new_entry['line'] or ''}|{claim}"


def judged_rows(path, key=rf.merged_key):
    if not os.path.exists(path):
        sys.exit(f"no judged file at {path}")
    return rf.read_rows(path, key)


def judged_verdicts(path, new, cands):
    verdict = {}
    for row in judged_rows(path):
        if len(row) < 3 or row[2] not in VERDICTS:
            continue
        nid, cid, verdict_kind = int(row[0]), row[1], row[2]
        if not cid.isdigit() or int(cid) not in cands.get(nid, []):
            print(f"new finding {nid}: judged against {cid or 'nothing'}, which was not among its candidates; ignoring that verdict", file=sys.stderr)
            continue
        if verdict_kind in ("regressed", "stale") and mf.is_credit(new[nid]):
            print(f"new finding {nid}: a credit judged {verdict_kind}; treating it as a duplicate of {cid}", file=sys.stderr)
            verdict_kind = "duplicate"
        verdict[nid] = (int(cid), verdict_kind)
    return verdict


def read_new_findings(path):
    new = {}
    for raw in rf.raw_entries(path, "n"):
        entry = mf.norm(dict(raw))
        entry["id"] = rf.entry_id(entry) or 0
        entry["_raw"] = raw
        new[entry["id"]] = entry
    return new


def append_candidates(new, carried):
    cands = {}
    for nid, new_entry in new.items():
        new_words = words(new_entry)
        scored = []
        for cid, carried_entry in carried.items():
            if not comparable(new_entry, carried_entry):
                continue
            sim = mf.jaccard(new_words, words(carried_entry))
            same = new_entry["file"] == carried_entry["file"]
            near = same and new_entry["line"] and carried_entry["line"] and abs(new_entry["line"] - carried_entry["line"]) <= 15
            if (same and (near or sim >= 0.25)) or sim >= 0.5:
                scored.append((sim + (0.5 if near else 0) + (0.2 if same else 0), cid))
        if scored:
            cands[nid] = [cid for _, cid in sorted(scored, reverse=True)[:3]]
    return cands


def write_append_candidates(run, cands, status, since):
    rf.write_rows(
        rf.reconcile_path(run, "append-candidates.tsv"),
        APPEND_CANDIDATE_HEADER,
        ([str(nid), str(cid), rf.status_of(status, cid), since.get(cid, {}).get("outcome", "")] for nid in sorted(cands) for cid in cands[nid]),
    )


def fold_into(entries, status, matches, cid, new_entry, verdict_kind):
    evidence = str(new_entry["_raw"].get("evidence", "")).strip()
    if cid in entries and evidence:
        entries[cid] = re.sub(r"(\n  evidence: )([^\n]*)", lambda match: match.group(1) + match.group(2) + " | " + evidence, entries[cid], count=1)
    if verdict_kind == "regressed" and rf.status_of(status, cid) == "fixed":
        status[cid] = {"status": "open", "ref": "", "date": ""}
        if cid in matches:
            matches[cid].update(how="reopened", cause=_cause(new_entry))


def append_entry(entries, new_entry, related):
    mid = mf.next_entry_id(entries)
    raw = {**new_entry["_raw"], "id": str(mid)}
    if related is not None:
        raw["related_to"] = str(related)
    entries[mid] = mf.format_entry([("id", mid)] + [(field, val) for field, val in raw.items() if field not in ("id", "_source") and val])
    return mid


AppendResult = namedtuple("AppendResult", "appended amap dropped counts")


def apply_verdicts(new, cands, verdict, entries, status, matches, since):
    folded = AppendResult([], {}, [], {verdict_kind: 0 for verdict_kind in VERDICTS})
    for nid, new_entry in sorted(new.items()):
        cid, verdict_kind = verdict.get(nid, (None, "different"))
        if verdict_kind == "regressed" and since.get(cid, {}).get("outcome") == "resolved":
            print(f"new finding {nid}: judged a regression of {cid}, but its recheck found it resolved; adding it as a separate finding", file=sys.stderr)
            verdict_kind = "different"
        folded.counts[verdict_kind] += 1
        if verdict_kind in ("duplicate", "regressed"):
            fold_into(entries, status, matches, cid, new_entry, verdict_kind)
        elif verdict_kind == "stale":
            folded.dropped.append((nid, cid))
        else:
            related = (cid if cid is not None else cands[nid][0]) if nid in cands else None
            mid = append_entry(entries, new_entry, related)
            folded.appended.append(mid)
            folded.amap[nid] = mid
    return folded


def write_append_results(run, folded):
    rf.write_appended(run, rf.read_appended(run) | set(folded.appended))
    rf.write_appended_map(run, folded.amap)
    with open(rf.reconcile_path(run, "dropped.tsv"), "a") as f:
        for nid, cid in folded.dropped:
            f.write(f"{nid}\t{cid}\tstale\n")


Recheck = namedtuple("Recheck", "prev pinfo")


def record_rechecks(recheck, cur, amap, matches):
    for pid, cid in amap.items():
        matches[cid] = {"prev_id": str(pid), "how": "recheck", **recheck.pinfo(pid)}
    seed_postings(recheck.prev, cur, amap.items())


def append_mode(new_path, cur, judged=None, recheck=None):
    """Fold findings from a delta review (or a recheck) into a run.

    Phase 1, without --judged: write reconcile/append-candidates.tsv, the
    carried findings each new one might duplicate (same file and near lines,
    or wording overlap), with the carried status and any recheck outcome.
    Nothing changes. If there are no candidates at all, phase 2 runs at once
    with every new finding appended.

    Phase 2, with --judged FILE (new_id, carried_id, verdict): duplicate folds
    the new evidence into the carried finding; regressed does that and reopens
    a carried finding marked fixed, recording what was found; stale drops the
    new finding (the fix already covered it); different, or no row, appends it
    as a new finding with related_to set when it had a candidate. A recheck
    that found the carried finding resolved (reconcile/since.tsv) wins over
    regressed: the new finding is appended as different instead."""
    header, entries = mf.read_entries(rf.merged_path(cur))
    carried, new = load(cur), read_new_findings(new_path)
    status, since = rf.read_status(cur), rf.read_since(cur)
    cands = append_candidates(new, carried)
    if judged is None and cands:
        write_append_candidates(cur, cands, status, since)
        print(
            f"{len(cands)} of {len(new)} new findings have candidate carried matches; judge reconcile/append-candidates.tsv, then rerun with --judged",
            file=sys.stderr,
        )
        return
    matches = rf.read_matches(cur)
    folded = apply_verdicts(new, cands, judged_verdicts(judged, new, cands) if judged else {}, entries, status, matches, since)
    if recheck:
        record_rechecks(recheck, cur, folded.amap, matches)
    mf.write_entries(rf.merged_path(cur), header, entries)
    rf.write_matches(cur, matches)
    rf.write_status(cur, status)
    write_append_results(cur, folded)
    counts = folded.counts
    print(
        f"incremental: {len(new)} new findings: {counts['duplicate']} duplicates, {counts['regressed']} regressions, "
        f"{counts['stale']} already covered by a fix, {len(folded.appended)} appended",
        file=sys.stderr,
    )


Posting = namedtuple("Posting", "posted kept groups")


def read_posting(run):
    return Posting(rf.read_posted(run), rf.read_kept_open(run), rf.read_groups(run))


def write_posting(run, posting):
    rf.write_posted(run, posting.posted)
    if posting.kept:
        rf.write_kept_open(run, posting.kept)
    if posting.groups:
        rf.write_groups(run, posting.groups)


def copy_new(src, dst):
    if os.path.exists(src) and not os.path.exists(dst):
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy2(src, dst)


def seed_posted(prev, cur, pid, cid, prev_posting, cur_posting):
    if pid not in prev_posting.posted or cid in cur_posting.posted:
        return False
    cur_posting.posted[cid] = prev_posting.posted[pid]
    if pid in prev_posting.kept:
        cur_posting.kept[cid] = prev_posting.kept[pid]
    for path in (rf.posted_path, rf.close_text_path):
        copy_new(path(prev, pid), path(cur, cid))
    return True


CARRIED_AS = {"pending": "pending", "submitted": "earlier", "earlier": "earlier"}


def seed_reviews(prev, cur, rows):
    for state, into in CARRIED_AS.items():
        for rid in rf.kept_body_ids(prev, (state,)):
            copy_new(rf.kept_body_path(prev, rid, state), rf.kept_body_path(cur, rid, into))
    if rf.kept_body_ids(prev, ("pending",)) | rf.review_ids(rows):
        copy_new(rf.review_text_path(prev), rf.review_text_path(cur))


def seed_groups(pid, carried, prev_posting, cur_posting):
    row = prev_posting.groups[pid]
    cid, lead = carried.get(pid), carried.get(rf.lead_of(prev_posting.groups, pid))
    if cid is None or lead is None:
        return False
    cur_posting.groups.setdefault(cid, {**row, "lead": str(lead)})
    return True


def seed_postings(prev, cur, pairs):
    prev_posting, cur_posting = read_posting(prev), read_posting(cur)
    carried = dict(pairs)
    seeded = [cid for pid, cid in pairs if seed_posted(prev, cur, pid, cid, prev_posting, cur_posting)]
    left_behind = [pid for pid in sorted(prev_posting.groups) if not seed_groups(pid, carried, prev_posting, cur_posting)]
    if seeded or len(left_behind) < len(prev_posting.groups):
        write_posting(cur, cur_posting)
    seed_reviews(prev, cur, {cid: cur_posting.posted[cid] for cid in seeded})
    return len(seeded), left_behind


def lost_line(lost, prev_finding_of):
    names = ", ".join(rf.numbered(pid, prev_finding_of) for pid in rf.in_number_order(lost, prev_finding_of))
    return f"{len(lost)} posted findings not found again ({names}); their threads come in as pull request comments"


def group_left_line(left_behind, groups, prev_finding_of):
    names = ", ".join(
        f"{rf.numbered(pid, prev_finding_of)} under {rf.numbered(rf.lead_of(groups, pid), prev_finding_of)}"
        for pid in rf.in_number_order(left_behind, prev_finding_of)
    )
    return f"{len(left_behind)} group{'s' if len(left_behind) > 1 else ''} left behind ({names})"


def loose_line(loose, prev_finding_of, cur_finding_of):
    current_of = dict(loose)
    names = ", ".join(
        f"{rf.numbered(pid, prev_finding_of)} with {rf.numbered(current_of[pid], cur_finding_of)}" for pid in rf.in_number_order(current_of, prev_finding_of)
    )
    return f"{len(loose)} posted findings matched only loosely, so their postings were not carried ({names}); their threads come in as pull request comments"


CARRIES_POSTINGS = ("judge", "recheck")


def carries_postings(how, prev_finding, cur_finding):
    if how in CARRIES_POSTINGS:
        return True
    return how == "line" and bool(prev_finding and cur_finding) and mf.jaccard(words(cur_finding), words(prev_finding)) >= TEXT_MATCH


def confident_pairs(prev, cur, pairs, matches):
    prev_found, cur_found = load(prev), load(cur)
    return [(pid, cid) for pid, cid in pairs if carries_postings(matches[cid]["how"], prev_found.get(pid), cur_found.get(cid))]


def seed_resolution(prev, cur, pid, cid, label):
    src = os.path.join(prev, "resolution", f"{pid}.md")
    dst = os.path.join(cur, "resolution", f"{cid}.md")
    if os.path.exists(src) and not os.path.exists(dst):
        write_text(dst, f"From the review in {label}:\n\n" + read_text(src))


def seed(prev, cur, label, prev_finding_of):
    matches, status = rf.read_matches(cur), rf.read_status(cur)
    os.makedirs(os.path.join(cur, "resolution"), exist_ok=True)
    carried = 0
    pairs = [(int(match["prev_id"]), cid) for cid, match in matches.items()]
    for pid, cid in pairs:
        match = matches[cid]
        if match["prev_status"] in ("in-progress", "wont-fix", "deferred") and cid not in status:
            status[cid] = {"status": match["prev_status"], "ref": match["prev_ref"], "date": ""}
            carried += 1
        seed_resolution(prev, cur, pid, cid, label)
    confident = confident_pairs(prev, cur, pairs, matches)
    seeded_posted, left_behind = seed_postings(prev, cur, confident)
    rf.write_status(cur, status)
    matched, prev_posted = {pid for pid, _ in pairs}, rf.read_posted(prev)
    lost = [pid for pid, row in sorted(prev_posted.items()) if rf.has_thread(row) and pid not in matched]
    loose = [(pid, cid) for pid, cid in pairs if pid in prev_posted and (pid, cid) not in confident]
    print(
        f"seeded {carried} statuses"
        + (f" and {seeded_posted} posted findings" if seeded_posted else "")
        + f" from {label}"
        + (f"; {lost_line(lost, prev_finding_of)}" if lost else "")
        + (f"; {loose_line(loose, prev_finding_of, rf.read_numbers(cur))}" if loose else "")
        + (f"; {group_left_line(left_behind, rf.read_groups(prev), prev_finding_of)}" if left_behind else ""),
        file=sys.stderr,
    )


def judged_same(path):
    pairs = []
    for row in judged_rows(path, key=str):
        if len(row) < 3 or row[2] != "same":
            continue
        if row[0].isdigit() and row[1].isdigit():
            pairs.append((int(row[0]), int(row[1])))
        else:
            print(f"judged row {row[0]!r}, {row[1]!r}: an id is not a number; skipped", file=sys.stderr)
    return pairs


def judged_matches(run, judged, pinfo):
    matches = rf.read_matches(run)
    for cid, pid in judged_same(judged):
        if cid not in matches and pid not in {int(match["prev_id"]) for match in matches.values()}:
            matches[cid] = {"prev_id": str(pid), "how": "judge", **pinfo(pid)}
    return matches


def proposed_matches(prev, cur, pinfo):
    pairs, cands = [], []
    for cid, cur_entry in cur.items():
        cur_words = words(cur_entry)
        for pid, prev_entry in prev.items():
            if not comparable(cur_entry, prev_entry):
                continue
            sim = mf.jaccard(cur_words, words(prev_entry))
            same_file = cur_entry["file"] == prev_entry["file"]
            near = same_file and cur_entry["line"] and prev_entry["line"] and abs(cur_entry["line"] - prev_entry["line"]) <= 15
            if same_file and (near and sim >= 0.2 or sim >= TEXT_MATCH):
                pairs.append((2 + sim, cid, pid, "line" if near else "text"))
            elif (same_file and sim >= 0.25) or (not same_file and sim >= 0.6):
                cands.append((sim, cid, pid))
    matches, used_p = {}, set()
    for score, cid, pid, how in sorted(pairs, reverse=True):
        if cid in matches or pid in used_p:
            continue
        used_p.add(pid)
        matches[cid] = {"prev_id": str(pid), "how": how, **pinfo(pid)}
    return matches, [(similarity, cid, pid) for similarity, cid, pid in sorted(cands, reverse=True) if cid not in matches and pid not in used_p]


def unmatched(prev, matches, prev_finding_of):
    matched = {int(match["prev_id"]) for match in matches.values()}
    return {pid: prev_entry for pid, prev_entry in sorted(prev.items()) if pid not in matched and pid in prev_finding_of and not mf.is_credit(prev_entry)}


def write_unmatched(run, left, pinfo):
    rf.write_unmatched(
        run,
        {
            pid: {**pinfo(pid), "location": f"{prev_entry['file']}:{prev_entry['line']}", "title": prev_entry.get("title") or prev_entry.get("claim", "")[:80]}
            for pid, prev_entry in left.items()
        },
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("prev", nargs="?", help="previous run (with --append, the run the rechecked findings come from)")
    parser.add_argument("cur", help="current run")
    parser.add_argument("--append", metavar="NEW_MERGED", help="fold findings from NEW_MERGED into CUR_RUN")
    parser.add_argument("--judged")
    parser.add_argument("--seed", action="store_true")
    args = parser.parse_args()
    prev_finding_of = rf.read_numbers(args.prev) if args.prev else {}
    pinfo = functools.partial(rf.previous_state, rf.read_status(args.prev), prev_finding_of) if args.prev else None
    if args.append:
        return append_mode(args.append, args.cur, args.judged, Recheck(args.prev, pinfo) if args.prev else None)
    if not args.prev:
        parser.error("PREV_RUN and CUR_RUN are required without --append")
    label = rf.run_label(args.prev)
    rf.write_previous(args.cur, label)
    if args.seed:
        return seed(args.prev, args.cur, label, prev_finding_of)
    prev, cur = load(args.prev), load(args.cur)
    matches, cands = (judged_matches(args.cur, args.judged, pinfo), []) if args.judged else proposed_matches(prev, cur, pinfo)
    rf.write_matches(args.cur, matches)
    rf.write_rows(
        rf.reconcile_path(args.cur, "candidates.tsv"), CANDIDATE_HEADER, [[str(cid), str(pid), f"{similarity:.2f}"] for similarity, cid, pid in cands]
    )
    left = unmatched(prev, matches, prev_finding_of)
    write_unmatched(args.cur, left, pinfo)
    print(f"previous {label}: {len(matches)} matched, {len(cands)} candidates for judging, {len(left)} reported earlier and not matched", file=sys.stderr)


if __name__ == "__main__":
    main()
