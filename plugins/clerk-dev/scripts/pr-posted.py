#!/usr/bin/env python3
"""Record the pull request posted from a worktree's branch, and the discussion items posted on it.

Usage:
  pr-posted.py record WORKTREE --number N --url URL                     # write the number and link (paths.py pr-posted)
  pr-posted.py show WORKTREE                                            # print "N<TAB>URL", or nothing when none was posted
  pr-posted.py record-discussion WORKTREE --item FILE_NAME --url URL    # record the comment posted for a discussion item (paths.py pr-discussion-posted)
  pr-posted.py discussion WORKTREE                                      # print "FILE_NAME<TAB>URL" per item posted on the pull request
  pr-posted.py reconcile-discussion WORKTREE < comments.json            # record the marked comments in what gh printed (see below)
  pr-posted.py sign-body WORKTREE                                       # end the pull request body (paths.py pr-body) with the assisted-by line

The pull request file is one line, "number<TAB>url", replaced on each record.
Readers call read(wt), which gives (number, url) or None.

A discussion item is named by its bare file name in the pr-discussion
directory, such as 01-retries.md, never a path. The discussion file has one
line per item, "file name<TAB>pull request number<TAB>url", and a re-record of
an item replaces its line. An item is recorded on the pull request read(wt)
gives, and record-discussion refuses when none is recorded. Readers call
read_posted_discussion(wt), which gives a dict of file name to url for the
items posted on that pull request only, so a new pull request for the branch
starts with nothing posted.

Each posted comment, a top-level one or a review comment on a line, starts
with the line discussion_marker(item) gives, so reconcile-discussion can find
on GitHub an item posted but never recorded, and pr-comments.py can tell the
author's own discussion items from reviewers' comments. reconcile-discussion
reads either JSON shape on stdin: `gh pr view N --json comments` prints
{"comments": [{"body", "url"}]}, and `gh api repos/O/R/pulls/N/comments`
prints [{"body", "html_url"}].
"""

import argparse, json, os, re, sys
import paths
import run_files as rf
from record_files import assisted_by, plugin_version

DISCUSSION_FIELDS = ("number", "url")
ITEM_NAME = re.compile(r"\d{2}-[a-z0-9-]+\.md")
MARKER_OPEN, MARKER_CLOSE = "<!-- clerk-dev discussion: ", " -->"
MARKER_LINE = re.compile(re.escape(MARKER_OPEN) + f"({ITEM_NAME.pattern})" + re.escape(MARKER_CLOSE))


def read(worktree):
    try:
        with open(paths.pr_posted(worktree)) as f:
            number, url = f.read().rstrip("\n").split("\t")
    except (OSError, ValueError):
        return None
    return (int(number), url) if number.isdecimal() else None


def record(worktree, number, url):
    os.makedirs(paths.ledger(worktree), exist_ok=True)
    with open(paths.pr_posted(worktree), "w") as f:
        f.write(f"{number}\t{url}\n")


def discussion_marker(item):
    return MARKER_OPEN + item + MARKER_CLOSE


def marked_item(body):
    lines = body.splitlines()
    match = MARKER_LINE.fullmatch(lines[0].strip()) if lines else None
    return match.group(1) if match else None


def read_discussion_rows(worktree):
    return rf.read_keyed(paths.pr_discussion_posted(worktree), DISCUSSION_FIELDS, key=lambda item: item or None)


def read_posted_discussion(worktree):
    posted = read(worktree)
    if not posted:
        return {}
    number = str(posted[0])
    return {item: row["url"] for item, row in read_discussion_rows(worktree).items() if row["number"] == number and row["url"]}


def posted_number(worktree):
    posted = read(worktree) or sys.exit("no pull request is recorded for this worktree; record it with pr-posted.py record first")
    return posted[0]


def record_posted_discussion(worktree, item, url):
    if not ITEM_NAME.fullmatch(item):
        sys.exit(f"--item {item!r} is not a discussion item's bare file name, such as 01-retries.md")
    rows = read_discussion_rows(worktree) | {item: {"number": str(posted_number(worktree)), "url": url}}
    rf.write_keyed(paths.pr_discussion_posted(worktree), DISCUSSION_FIELDS, rows, header=None, order=list)


def bodies_and_links(github_comments):
    if isinstance(github_comments, list):
        return [(comment["body"], comment["html_url"]) for comment in github_comments]
    return [(comment["body"], comment["url"]) for comment in github_comments["comments"]]


def reconcile_discussion(worktree, github_comments):
    posted_number(worktree)
    marked = {item: url for body, url in bodies_and_links(github_comments) if (item := marked_item(body))}
    for item, url in marked.items():
        record_posted_discussion(worktree, item, url)
    return list(marked)


def signed(body):
    earlier_line = assisted_by("Description", None).removesuffix("</sub>")
    lines = body.split("\n")
    while lines and (not lines[-1].strip() or lines[-1].startswith(earlier_line)):
        lines.pop()
    return "\n".join(lines) + "\n\n" + assisted_by("Description", plugin_version()) + "\n"


def sign_body(worktree):
    with open(paths.pr_body(worktree), encoding="utf-8") as f:
        body = f.read()
    with open(paths.pr_body(worktree), "w", encoding="utf-8") as f:
        f.write(signed(body))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="pr-posted.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    subparsers = parser.add_subparsers(dest="cmd", required=True)
    record_parser = subparsers.add_parser("record")
    record_parser.add_argument("wt")
    record_parser.add_argument("--number", type=int, required=True)
    record_parser.add_argument("--url", required=True)
    subparsers.add_parser("show").add_argument("wt")
    record_discussion_parser = subparsers.add_parser("record-discussion")
    record_discussion_parser.add_argument("wt")
    record_discussion_parser.add_argument("--item", required=True, metavar="FILE_NAME", help="the item's bare file name, such as 01-retries.md")
    record_discussion_parser.add_argument("--url", required=True)
    subparsers.add_parser("discussion").add_argument("wt")
    subparsers.add_parser("reconcile-discussion").add_argument("wt")
    subparsers.add_parser("sign-body").add_argument("wt")
    args = parser.parse_args(argv)
    worktree = os.path.abspath(args.wt)
    if args.cmd == "record":
        record(worktree, args.number, args.url)
    elif args.cmd == "record-discussion":
        record_posted_discussion(worktree, args.item, args.url)
    elif args.cmd == "discussion":
        for item, url in read_posted_discussion(worktree).items():
            print(item, url, sep="\t")
    elif args.cmd == "reconcile-discussion":
        for item in reconcile_discussion(worktree, json.load(sys.stdin)):
            print(item)
    elif args.cmd == "sign-body":
        sign_body(worktree)
    elif posted := read(worktree):
        print(*posted, sep="\t")


if __name__ == "__main__":
    main()
