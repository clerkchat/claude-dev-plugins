#!/usr/bin/env python3
"""Record the pull request posted from a worktree's branch, and the discussion comments posted on it.

Usage:
  pr-posted.py record WORKTREE --number N --url URL           # write the number and link (paths.py pr-posted)
  pr-posted.py show WORKTREE                                  # print "N<TAB>URL", or nothing when none was posted
  pr-posted.py record-comment WORKTREE --item FILE --url URL  # record the comment posted for a discussion item (paths.py pr-comments)
  pr-posted.py comments WORKTREE                              # print "FILE<TAB>URL" per comment posted

The pull request file is one line, "number<TAB>url", replaced on each record.
Readers call read(wt), which gives (number, url) or None. The comments file
has one line per discussion item, "file name<TAB>url", and a re-record of an
item replaces its line. Readers call read_comments(wt), which gives a dict of
file name to url.
"""

import argparse, os
import paths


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


def read_comments(worktree):
    try:
        with open(paths.pr_comments(worktree)) as f:
            lines = f.read().splitlines()
    except OSError:
        return {}
    comments = {}
    for line in lines:
        fields = line.split("\t")
        if len(fields) == 2 and all(fields):
            item, url = fields
            comments[item] = url
    return comments


def record_comment(worktree, item, url):
    comments = read_comments(worktree) | {item: url}
    os.makedirs(paths.ledger(worktree), exist_ok=True)
    with open(paths.pr_comments(worktree), "w") as f:
        f.writelines(f"{posted_item}\t{posted_url}\n" for posted_item, posted_url in comments.items())


def main(argv=None):
    parser = argparse.ArgumentParser(prog="pr-posted.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    subparsers = parser.add_subparsers(dest="cmd", required=True)
    record_parser = subparsers.add_parser("record")
    record_parser.add_argument("wt")
    record_parser.add_argument("--number", type=int, required=True)
    record_parser.add_argument("--url", required=True)
    subparsers.add_parser("show").add_argument("wt")
    record_comment_parser = subparsers.add_parser("record-comment")
    record_comment_parser.add_argument("wt")
    record_comment_parser.add_argument("--item", required=True)
    record_comment_parser.add_argument("--url", required=True)
    subparsers.add_parser("comments").add_argument("wt")
    args = parser.parse_args(argv)
    worktree = os.path.abspath(args.wt)
    if args.cmd == "record":
        record(worktree, args.number, args.url)
    elif args.cmd == "record-comment":
        record_comment(worktree, args.item, args.url)
    elif args.cmd == "comments":
        for item, url in read_comments(worktree).items():
            print(item, url, sep="\t")
    elif posted := read(worktree):
        print(*posted, sep="\t")


if __name__ == "__main__":
    main()
