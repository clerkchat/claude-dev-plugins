#!/usr/bin/env python3
"""Bring a pull request's human review comments into a review run.

Usage:
  pr-comments.py RUN_DIR [--pr N] [--repo PATH]   # fetch, add new comments, propose links
  pr-comments.py RUN_DIR --judged FILE            # apply judge decisions on candidates

Fetches review threads (inline comments with replies, resolved and outdated
state), review summaries with a body, and conversation comments through `gh`.
Comments already brought in (by GitHub id, recorded in
pr/seen.tsv) are updated in place, never duplicated.

Each new comment gets up to five candidate agent findings in
pr/candidates.tsv, ranked by wording overlap, same file, and same directory.
Nothing is linked automatically: human comments are phrased too differently
for word overlap, and nearby lines often hold a different defect. A judge
reads each comment with its candidates and decides; --judged applies its
lines "pr_id<TAB>finding_id<TAB>same|different" (at most one `same` per
comment). A linked comment
renders inside the finding's card; an unlinked one renders as its own card in
the "Pull request comments" section.

Three skip rules keep noise out. A conversation comment by a noise bot
(Linear, Vercel, Netlify, Codecov) is skipped; review threads and review
summaries are never skipped by author. A conversation comment or a thread
whose first comment opens with the marker of a discussion item the pr-draft
skill posted (pr-posted.py discussion_marker) is the author's own and is
skipped. A comment, thread, or
review whose whole text is a short courtesy phrase (LGTM, thanks, a thumbs up)
is skipped; a thread only when every comment in it is. Skipped comments are recorded in pr/seen.tsv with
their reason, never come back, and are counted by reason in the summary.
Every APPROVED review not posted by this run is recorded with its author in
pr/approvals.tsv, rewritten on each import, for the report's "Approved by" line.
"""

import argparse, datetime, json, os, re, sys
from atomic_files import write_text
from collections import Counter, namedtuple
from gh_api import graphql, pr_number, repo_owner_name
from loading import load_script
import reconcile as reconcile_script
import run_files as rf

mf = reconcile_script.mf
pr_posted = load_script("pr-posted.py")

THREAD_LIMIT = 100
REVIEW_LIMIT = 100
Q = (
    """query($o:String!,$r:String!,$n:Int!){repository(owner:$o,name:$r){pullRequest(number:$n){
number url headRefName
reviewThreads(first:"""
    + str(THREAD_LIMIT)
    + """){totalCount nodes{id isResolved isOutdated viewerCanResolve path line startLine originalLine
  comments(first:50){nodes{databaseId author{login} viewerDidAuthor body url createdAt pullRequestReview{state}}}}}
reviews(first:"""
    + str(REVIEW_LIMIT)
    + """){totalCount nodes{databaseId author{login} body state url}}
comments(first:100){nodes{databaseId author{login} body url}}}}}"""
)


def words(entry):
    """Words of the title and claim, with identifiers split into their parts
    (TestScenario, test_scenario, and testScenario all give test, scenario)."""
    text = entry.get("title", "") + " " + entry.get("claim", "")
    text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text).replace("_", " ")
    return {word for word in re.findall(r"[a-z][a-z0-9]{2,}", text.lower()) if word not in mf.STOP}


def one_line(text, limit=300):
    squeezed = re.sub(r"<img[^>]*>", "[image]", text)
    squeezed = re.sub(r"```.*?```", "[code]", squeezed, flags=re.S)
    squeezed = re.sub(r"\s+", " ", squeezed).strip()
    return squeezed if len(squeezed) <= limit else squeezed[: limit - 1].rsplit(" ", 1)[0] + " ..."


def title_from(text):
    line = one_line(text, 400)
    first = re.split(r"(?<=[.?!])\s", line)[0]
    return first if len(first) <= 90 else first[:87].rsplit(" ", 1)[0]


def short_reply(author, body):
    return author, one_line(body, 200)


def join_replies(replies):
    return rf.joined_replies(short_reply(author, body) for author, body in replies)


def add_reply(replies, author, body):
    return [*replies, short_reply(author, body)]


class GithubComment(
    namedtuple("GithubComment", "kind gid author body url path line oline replies resolved outdated state", defaults=("", None, None, (), False, False, ""))
):
    __slots__ = ()

    @property
    def key(self):
        return f"{self.kind}:{self.gid}"


def github_state(comment):
    return ", ".join(
        part
        for part in (
            "resolved" if comment.resolved else "",
            "outdated" if comment.outdated else "",
            comment.state.lower() if comment.state and comment.state != "COMMENTED" else "",
        )
        if part
    )


def entry(mid, comment):
    fields = {
        "lens": "pr-review",
        "source": "github",
        "slice": "pull-request",
        "severity": "major",
        "confidence": "100",
        "file": comment.path or "(pull request)",
        "line": str(comment.line or comment.oline or ""),
        "title": title_from(comment.body),
        "claim": one_line(comment.body, 1200),
        "author": comment.author,
        "url": comment.url,
        "github_id": comment.key,
        "replies": join_replies(comment.replies),
        "github_state": github_state(comment),
        "evidence": f"Comment by @{comment.author} on the pull request"
        + (f", originally at line {comment.oline}" if comment.oline and comment.oline != comment.line else ""),
    }
    return mf.format_entry([("id", mid)] + [(field, value) for field, value in fields.items() if value not in ("", None)])


def login(comment):
    return (comment.get("author") or {}).get("login", "ghost")


def comment_item(kind, comment, **fields):
    return GithubComment(kind, comment["databaseId"], login(comment), comment["body"], comment["url"], **fields)


def root_of(thread):
    return thread["comments"]["nodes"][0]


def is_pending(comment):
    return (comment.get("pullRequestReview") or {}).get("state") == "PENDING"


def replies_of(thread):
    return [(login(comment), comment["body"]) for comment in thread["comments"]["nodes"][1:] if not is_pending(comment)]


def thread_item(thread):
    return comment_item(
        "thread",
        root_of(thread),
        path=thread["path"],
        line=thread["line"],
        oline=thread["originalLine"],
        replies=replies_of(thread),
        resolved=thread["isResolved"],
        outdated=thread["isOutdated"],
    )


def has_body(comment):
    return bool(comment["body"].strip())


def submitted_reviews(pull_request):
    return [review for review in pull_request["reviews"]["nodes"] if review["state"] != "PENDING"]


NOISE_BOTS = frozenset({"linear[bot]", "vercel[bot]", "netlify[bot]", "codecov[bot]", "codecov-commenter"})
COURTESY_WORDS = frozenset(
    {
        "lgtm",
        "thanks",
        "thank",
        "you",
        "ty",
        "thx",
        "approved",
        "nice",
        "done",
        "great",
        "good",
        "looks",
        "to",
        "me",
        "ship",
        "it",
        "work",
        "awesome",
        "perfect",
        "+1",
    }
)
COURTESY_MAX_WORDS = 5
NOT_WORD_CHARS = re.compile(r"[^\w\s+\u0080-\U0010ffff]|\ufe0f")


def is_courtesy_word(word):
    return word in COURTESY_WORDS or not word.isascii() and not any(char.isalnum() for char in word)


def is_courtesy(body):
    tokens = NOT_WORD_CHARS.sub("", body.lower()).split()
    return 0 < len(tokens) <= COURTESY_MAX_WORDS and all(map(is_courtesy_word, tokens))


def skip_reason(comment):
    if comment.kind == "comment" and comment.author.lower() in NOISE_BOTS:
        return "bot"
    if pr_posted.marked_item(comment.body):
        return "own discussion"
    return "courtesy" if all(is_courtesy(body) for body in (comment.body, *(reply_body for _, reply_body in comment.replies))) else ""


def is_own(review, own_review_ids):
    return str(review["databaseId"]) in own_review_ids


def commented_reviews(pull_request):
    return [review for review in submitted_reviews(pull_request) if has_body(review)]


def github_items(pull_request, threads, own_review_ids=()):
    return (
        [thread_item(thread) for thread in threads]
        + [comment_item("review", review, state=review["state"]) for review in commented_reviews(pull_request) if not is_own(review, own_review_ids)]
        + [comment_item("comment", comment) for comment in pull_request["comments"]["nodes"] if has_body(comment)]
    )


Threads = namedtuple("Threads", "linked imported left_out unread")


def sort_threads(pull_request, linking):
    linked, imported, left_out = {}, [], 0
    for thread in pull_request["reviewThreads"]["nodes"]:
        if not thread["comments"]["nodes"]:
            continue
        root = root_of(thread)
        if root["databaseId"] in linking:
            linked[linking[root["databaseId"]]] = thread
        elif is_pending(root):
            left_out += 1
        else:
            imported.append(thread)
    unread = pull_request["reviewThreads"].get("totalCount", 0) - len(pull_request["reviewThreads"]["nodes"])
    return Threads(linked, imported, left_out, max(unread, 0))


def flag(active):
    return "1" if active else "0"


def thread_span(thread):
    return rf.line_span(thread.get("startLine") or thread["line"], thread["line"]) if thread["line"] else ""


def thread_row(thread, today):
    root = root_of(thread)
    state = "pending" if is_pending(root) else "resolved" if thread["isResolved"] else "open"
    return {
        "comment_id": str(root["databaseId"]),
        "thread_id": thread["id"],
        "state": state,
        "outdated": flag(thread["isOutdated"]),
        "can_resolve": flag(thread.get("viewerCanResolve")),
        "by_viewer": flag(root.get("viewerDidAuthor")),
        "line": thread_span(thread),
        "replies": [short_reply(author, body) for author, body in replies_of(thread)],
        "date": today,
    }


def missing_row(posted, today):
    return {
        "comment_id": posted["comment_id"],
        "thread_id": posted["thread_id"],
        "state": "missing",
        "outdated": "0",
        "can_resolve": "0",
        "by_viewer": "0",
        "line": "",
        "replies": [],
        "date": today,
    }


def unlinked_row(known, mid, posted, unread, today):
    return known.get(mid) if unread else missing_row(posted, today)


def link_threads(run, posted, pull_request, today):
    posted = {mid: row for mid, row in posted.items() if rf.has_thread(row)}
    threads = sort_threads(pull_request, {int(row["comment_id"]): mid for mid, row in posted.items()})
    if posted:
        known = rf.read_threads(run)
        rows = {
            mid: thread_row(threads.linked[mid], today) if mid in threads.linked else unlinked_row(known, mid, row, threads.unread, today)
            for mid, row in posted.items()
        }
        rf.write_threads(run, {mid: row for mid, row in rows.items() if row})
    return threads


Folded = namedtuple("Folded", "new_ids updated linked left_out unread_threads skipped approvals unread_reviews", defaults=(Counter(), 0, 0))


def fetch(owner, name, pr, cwd):
    return graphql(Q, {"o": owner, "r": name, "n": pr}, cwd)["data"]["repository"]["pullRequest"]


def pr_dir(run):
    directory = os.path.join(run, "pr")
    os.makedirs(directory, exist_ok=True)
    return directory


SEEN_FIELDS = ("merged_id", "skipped")


def seen_path(run):
    return os.path.join(run, "pr", "seen.tsv")


def read_seen(run):
    return rf.read_keyed(seen_path(run), SEEN_FIELDS, key=str)


def seen_order(item):
    key, row = item
    return (0, int(row["merged_id"]), key) if row["merged_id"].isdigit() else (1, 0, key)


def write_seen(run, seen):
    rf.write_keyed(seen_path(run), SEEN_FIELDS, dict(sorted(seen.items(), key=seen_order)), header=None, order=list)


DUPLICATE_OF = re.compile(r"\n  duplicate_of: (\d+)")


def duplicate_of(text):
    match = DUPLICATE_OF.search(text)
    return match.group(1) if match else None


def linked_to(text, fid):
    return f"{text}\n  duplicate_of: {fid}"


def refreshed(mid, comment, old):
    dup = duplicate_of(old)
    return linked_to(entry(mid, comment), dup) if dup else entry(mid, comment)


def import_items(run, items):
    header, entries = mf.read_entries(rf.merged_path(run))
    seen = read_seen(run)
    new_ids, updated, skipped = [], 0, Counter()
    for comment in items:
        row = seen.get(comment.key, {})
        if row.get("skipped"):
            continue
        if row.get("merged_id", "").isdigit():
            mid = int(row["merged_id"])
            if mid in entries:
                entries[mid] = refreshed(mid, comment, entries[mid])
                updated += 1
        elif reason := skip_reason(comment):
            seen[comment.key] = {"merged_id": "", "skipped": reason}
            skipped[reason] += 1
        else:
            mid = mf.next_entry_id(entries)
            new_ids.append(mid)
            seen[comment.key] = {"merged_id": str(mid), "skipped": ""}
            entries[mid] = entry(mid, comment)
    mf.write_entries(rf.merged_path(run), header, entries)
    write_seen(run, seen)
    return new_ids, updated, skipped


VERDICTS = ("APPROVED", "CHANGES_REQUESTED", "DISMISSED")


def latest_verdicts(pull_request):
    return {login(review): review for review in submitted_reviews(pull_request) if review["state"] in VERDICTS}


def approvals_of(pull_request, own_review_ids, today):
    return {
        review["databaseId"]: {"author": login(review), "date": today}
        for review in latest_verdicts(pull_request).values()
        if review["state"] == "APPROVED" and not is_own(review, own_review_ids)
    }


def unread_reviews(pull_request):
    return max(pull_request["reviews"].get("totalCount", 0) - len(pull_request["reviews"]["nodes"]), 0)


def fold_in(run, pull_request, today):
    pr_directory = pr_dir(run)
    write_text(os.path.join(pr_directory, "comments.json"), json.dumps(pull_request, indent=1))
    write_text(os.path.join(pr_directory, "pr.txt"), f"{pull_request['number']}\t{pull_request['url']}\n")
    posted = rf.read_posted(run)
    threads = link_threads(run, posted, pull_request, today)
    own = rf.own_reviews(run, posted)
    linked_reviews = sum(is_own(review, own) for review in commented_reviews(pull_request))
    new_ids, updated, skipped = import_items(run, github_items(pull_request, threads.imported, own))
    approvals = approvals_of(pull_request, own, today)
    rf.write_approvals(run, approvals)
    return Folded(
        new_ids, updated, len(threads.linked) + linked_reviews, threads.left_out, threads.unread, skipped, len(approvals), unread_reviews(pull_request)
    )


CANDIDATE_HEADER = ("pr_id", "finding_id", "score")


def shortlist(run, new_ids):
    allm = reconcile_script.load(run)
    agents = {entry_id: entry for entry_id, entry in allm.items() if entry.get("lens") != "pr-review" and not mf.is_credit(entry)}
    reported = set(rf.read_numbers(run))
    rows = []
    for mid in new_ids:
        new_entry = allm[mid]
        new_words = words(new_entry)
        scored = []
        cdir = os.path.dirname(new_entry["file"])
        for fid, agent_entry in agents.items():
            sim = mf.jaccard(new_words, words(agent_entry))
            score = (
                sim
                + (0.3 if agent_entry["file"] == new_entry["file"] else 0)
                + (0.1 if cdir and os.path.dirname(agent_entry["file"]) == cdir else 0)
                + (0.05 if fid in reported else 0)
            )
            scored.append((score, fid))
        ranked = sorted(scored, reverse=True)
        keep = [candidate for candidate in ranked if candidate[0] >= 0.12][:5] or ranked[:3]
        if len(keep) < 3:
            keep = ranked[:3]
        for score, fid in keep:
            rows.append((mid, fid, score))
    rf.write_rows(os.path.join(pr_dir(run), "candidates.tsv"), CANDIDATE_HEADER, ([str(mid), str(fid), f"{row_score:.2f}"] for mid, fid, row_score in rows))
    return rows


def apply_judged(run, judged):
    header, entries = mf.read_entries(rf.merged_path(run))
    links = 0
    for row in reconcile_script.judged_rows(judged):
        if len(row) >= 3 and row[2] == "same":
            pid, fid = int(row[0]), row[1]
            if pid in entries and duplicate_of(entries[pid]) is None:
                entries[pid] = linked_to(entries[pid], fid)
                links += 1
    mf.write_entries(rf.merged_path(run), header, entries)
    return links


SKIPPED_REASONS = {"bot": "from noise bots", "own discussion": "own discussion items", "courtesy": "courtesy-only"}


def skipped_part(skipped):
    return f"{sum(skipped.values())} skipped (" + ", ".join(f"{skipped[reason]} {text}" for reason, text in SKIPPED_REASONS.items() if skipped[reason]) + ")"


def summary(pr, folded, rows):
    parts = [f"{len(folded.new_ids)} new comments", f"{folded.updated} updated"]
    if folded.skipped:
        parts.append(skipped_part(folded.skipped))
    if folded.approvals:
        parts.append(f"{folded.approvals} approval" + "s" * (folded.approvals > 1))
    if folded.linked:
        parts.append(f"{folded.linked} posted findings linked")
    if folded.left_out:
        parts.append(f"{folded.left_out} threads of your own pending review left out")
    parts.append(f"{len(rows)} candidate links for {len({row[0] for row in rows})} comments to judge")
    if folded.unread_threads:
        parts.append(
            f"{folded.unread_threads} review threads past the first {THREAD_LIMIT} not read; a posted finding among them keeps the thread state last read"
        )
    if folded.unread_reviews:
        parts.append(f"{folded.unread_reviews} reviews past the first {REVIEW_LIMIT} not read; the approval line may miss a later verdict")
    return f"PR #{pr}: " + ", ".join(parts)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("run")
    parser.add_argument("--pr", type=int)
    parser.add_argument("--repo", default=".")
    parser.add_argument("--judged")
    args = parser.parse_args()
    if args.judged:
        links = apply_judged(args.run, args.judged)
        print(f"linked {links} pull request comments after judging", file=sys.stderr)
        return
    pr = args.pr or pr_number(args.repo)
    folded = fold_in(args.run, fetch(*repo_owner_name(args.repo), pr, args.repo), datetime.date.today().isoformat())
    print(summary(pr, folded, shortlist(args.run, folded.new_ids)), file=sys.stderr)


if __name__ == "__main__":
    main()
