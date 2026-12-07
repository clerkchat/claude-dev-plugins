#!/usr/bin/env python3
import argparse, os, sys
from collections import Counter
from records import load_script
from gitutil import git

DEFAULT_CAP = 40
measure_patch = load_script("measure-patch.py")


def tracked(repo, rel):
    return [path for path in git(repo, "ls-files", "-z", "--", rel, check=True).split("\0") if path]


def repo_relative(repo, path):
    rel = os.path.relpath(os.path.realpath(os.path.join(repo, path)), repo)
    if rel == ".." or rel.startswith(".." + os.sep):
        sys.exit(f"{path} is not under {repo}")
    return rel


def expand(repo, path):
    rel = repo_relative(repo, path)
    full = os.path.join(repo, rel)
    if os.path.isfile(full):
        return [rel], True
    if os.path.isdir(full):
        return tracked(repo, rel), False
    sys.exit(f"{path} does not exist under {repo}")


def as_added(repo, rel):
    full = os.path.join(repo, rel)
    try:
        with open(full, "rb") as f:
            lines = f.read().count(b"\n")
    except OSError as e:
        sys.exit(f"cannot read {full}: {e.strerror}")
    return {"file": rel, "bytes": os.path.getsize(full), "added": lines, "removed": 0}


def kept(repo, rel, globs):
    return os.path.isfile(os.path.join(repo, rel)) and not measure_patch.reason(as_added(repo, rel), globs)


def resolve(repo, paths, extra):
    files = set()
    for path in paths:
        found, named = expand(repo, path)
        globs = measure_patch.DEFAULT_GLOBS + ([] if named else extra)
        files.update(rel for rel in found if kept(repo, rel, globs))
    return sorted(os.path.join(repo, rel) for rel in files)


def totals(repo, files):
    sized = [as_added(repo, os.path.relpath(path, repo)) for path in files]
    return sum(file["added"] for file in sized), sum(measure_patch.estimate_tokens(file["bytes"]) for file in sized)


def directory_counts(repo, files):
    counts = Counter(os.path.relpath(os.path.dirname(path), repo) for path in files)
    return [f"  {directory}/: {count}" for directory, count in sorted(counts.items())]


def main():
    parser = argparse.ArgumentParser(prog="survey-files.py")
    parser.add_argument("repo")
    parser.add_argument("paths", nargs="+")
    parser.add_argument("--cap", default=str(DEFAULT_CAP))
    parser.add_argument("--exclude", action="append", default=[])
    parser.add_argument("--out", required=True)
    args = parser.parse_args()
    if os.path.exists(args.out):
        os.remove(args.out)
    if not args.cap.isdigit() or int(args.cap) < 1:
        parser.error("--cap must be at least 1")
    args.cap = int(args.cap)
    repo = os.path.realpath(args.repo)
    files = resolve(repo, args.paths, args.exclude)
    if not files:
        sys.exit("no files to survey after exclusions")
    if len(files) > args.cap:
        print("\n".join([f"{len(files)} files, over the cap of {args.cap}; narrow the target:"] + directory_counts(repo, files)))
        sys.exit(1)
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write("\n".join(files) + "\n")
    lines, tokens = totals(repo, files)
    print(f"{len(files)} file{'' if len(files) == 1 else 's'}, {lines:,} lines, ~{tokens:,} tokens in {args.out}")


if __name__ == "__main__":
    main()
