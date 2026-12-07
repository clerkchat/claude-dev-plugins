#!/usr/bin/env python3
"""Record the pull request posted from a worktree's branch.

Usage:
  pr-posted.py record WORKTREE --number N --url URL   # write the number and link (paths.py pr-posted)
  pr-posted.py show WORKTREE                          # print "N<TAB>URL", or nothing when none was posted

The file is one line, "number<TAB>url", replaced on each record. Readers call
read(wt), which gives (number, url) or None.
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


def main(argv=None):
    parser = argparse.ArgumentParser(prog="pr-posted.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    subparsers = parser.add_subparsers(dest="cmd", required=True)
    record_parser = subparsers.add_parser("record")
    record_parser.add_argument("wt")
    record_parser.add_argument("--number", type=int, required=True)
    record_parser.add_argument("--url", required=True)
    subparsers.add_parser("show").add_argument("wt")
    args = parser.parse_args(argv)
    worktree = os.path.abspath(args.wt)
    if args.cmd == "record":
        record(worktree, args.number, args.url)
    elif posted := read(worktree):
        print(*posted, sep="\t")


if __name__ == "__main__":
    main()
