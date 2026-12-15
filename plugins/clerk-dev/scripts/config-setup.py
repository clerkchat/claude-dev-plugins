#!/usr/bin/env python3
import argparse, datetime, os, re, sys
from atomic_files import read_text
import config, gitutil, paths, record_files, records

DEPTH = 3
WORKSPACE_SOURCE = "workspace.md"


def real(path):
    return os.path.realpath(os.path.expanduser(path))


def unique(values):
    return list(dict.fromkeys(values))


def holds_home(root):
    home = real("~")
    return home == root or home.startswith(root.rstrip(os.sep) + os.sep)


def home_problem(root):
    return f"search root {root} is or contains $HOME; name a directory below it"


def common_of(path):
    directory = path if os.path.isdir(path) else os.path.dirname(path)
    common = gitutil.common_dir(directory) if os.path.isdir(directory) else ""
    return os.path.realpath(common) if common else ""


def walk(root, depth=DEPTH):
    if os.path.exists(os.path.join(root, ".git")):
        yield root
        return
    if depth == 0:
        return
    try:
        entries = sorted(os.scandir(root), key=lambda entry: entry.name)
    except OSError:
        return
    for entry in entries:
        if not entry.name.startswith(".") and entry.is_dir(follow_symlinks=False):
            yield from walk(entry.path, depth - 1)


def derived_name(checkout, common):
    url = gitutil.git(checkout, "remote", "get-url", "origin")
    if url:
        return re.sub(r"\.git$", "", url.rstrip("/").split("/")[-1].split(":")[-1])
    return os.path.basename(os.path.dirname(common))


def follows_default(checkout, worktree):
    return worktree.path == os.path.join(os.path.dirname(checkout), worktree.branch)


class Scan:
    def __init__(self):
        self.commons, self.seen, self.notes, self.read, self.walked = [], [], [], set(), set()
        self.workspace_names, self.listed = {}, {}

    def add(self, path):
        common = common_of(path)
        if common and common not in self.commons:
            self.commons.append(common)
        return common

    def worktrees_of(self, common):
        if common not in self.listed:
            self.listed[common] = gitutil.worktrees(config.checkout_of(common))
        return self.listed[common]

    def walk(self, root):
        if root in self.walked:
            return []
        self.walked.add(root)
        found = list(walk(root))
        self.seen += found
        return [self.add(directory) for directory in found]

    def path(self, path):
        if not self.add(real(path)):
            self.notes.append(f"not a repository: {path}")

    def workspace(self, directory):
        workspace_path = os.path.realpath(paths.workspace(directory))
        if workspace_path in self.read or not os.path.exists(workspace_path):
            return
        self.read.add(workspace_path)
        for name, path in record_files.workspace(directory)[1].items():
            common = self.add(real(path)) if path and os.path.exists(real(path)) else ""
            if common:
                self.workspace_names.setdefault(common, []).append(name)
            else:
                self.notes.append(f"{WORKSPACE_SOURCE} in {directory}: row {name} names {path or 'no path'}, which does not exist; skipped")

    def workspaces(self):
        listed = [worktree.path for common in list(self.commons) for worktree in self.worktrees_of(common)]
        for directory in unique(self.seen + listed):
            self.workspace(directory)

    def repo(self, common):
        checkout = config.checkout_of(common)
        from_git = derived_name(checkout, common)
        given = unique(self.workspace_names.get(common, []))
        name = given[0] if given else from_git
        others = [candidate for candidate in unique(given + [from_git]) if candidate != name]
        if given and others:
            self.notes.append(f"name {name} for {checkout} is from {WORKSPACE_SOURCE}; also called {', '.join(others)}")
        main = gitutil.origin_head(checkout)
        if not main:
            self.notes.append(f"no origin/HEAD in {checkout}: run git remote set-head origin --auto there or fill in its {config.MAIN} cell")
        return config.Repo(name, checkout, main)

    def pattern(self):
        worktrees = [
            (config.checkout_of(common), worktree)
            for common in self.commons
            for worktree in self.worktrees_of(common)
            if worktree.path != config.checkout_of(common) and worktree.branch
        ]
        nonstandard = [worktree for checkout, worktree in worktrees if not follows_default(checkout, worktree)]
        if nonstandard:
            self.notes.append(
                f"worktree paths do not all follow {config.DEFAULT_PATTERN}: " + ", ".join(f"{worktree.path} ({worktree.branch})" for worktree in nonstandard)
            )
        return config.DEFAULT_PATTERN


def proposed_roots(scan, own, extra):
    base = os.path.dirname(config.checkout_of(own))
    if holds_home(base):
        scan.notes.append(f"not proposing {base}: it is or contains $HOME")
        return extra
    roots = [base]
    parent = os.path.dirname(base)
    if set(scan.walk(base)) <= {own} and not holds_home(parent):
        scan.notes.append(f"proposed root {parent}: {base} holds only this repository's worktrees")
        roots.append(parent)
    return roots + extra


def merged_roots(scan, existing, proposed, had):
    kept = {real(root) for root in existing.search_roots}
    new = [root for root in unique(proposed) if root not in kept]
    if had:
        scan.notes += [f"new: {root}" for root in new]
    return existing.search_roots + new


def moved_main(repo):
    head = gitutil.origin_head(real(repo.checkout)) if repo.main else ""
    return (
        f"main moved: {repo.name} has {config.MAIN} {repo.main}, but origin/HEAD in {repo.checkout} is {head}; update the cell"
        if head and head != repo.main
        else ""
    )


def merged_repos(scan, existing, had):
    kept = {real(repo.checkout) for repo in existing.repos}
    present = [repo for repo in existing.repos if os.path.isdir(real(repo.checkout))]
    scan.notes += [f"missing: {repo.name} {repo.checkout} no longer exists" for repo in existing.repos if repo not in present]
    scan.notes += [note for note in map(moved_main, present) if note]
    new = [scan.repo(common) for common in scan.commons if config.checkout_of(common) not in kept]
    if had:
        scan.notes += [f"new: {repo.name}" for repo in new]
    return existing.repos + new


def scan(worktree, roots, paths, out):
    worktree, out = os.path.abspath(worktree), os.path.abspath(out)
    own = common_of(worktree)
    if not own:
        sys.exit(config.NOT_A_REPOSITORY.format(worktree))
    extra = [real(root_path) for root_path in roots]
    refused = next((root_path for root_path in extra if holds_home(root_path)), None)
    if refused:
        sys.exit(home_problem(refused))
    had = os.path.exists(config.path())
    existing = config.read_raw(config.path())
    scanner = Scan()
    proposed = proposed_roots(scanner, own, extra)
    for root in unique(proposed + [real(root_path) for root_path in existing.search_roots]):
        if holds_home(root):
            scanner.notes.append(f"not walking {root}: it is or contains $HOME")
        else:
            scanner.walk(root)
    for path in paths:
        scanner.path(path)
    scanner.add(worktree)
    scanner.seen.append(worktree)
    scanner.workspaces()
    cfg = config.Config(
        merged_roots(scanner, existing, proposed, had), merged_repos(scanner, existing, had), existing.pattern or scanner.pattern(), existing.after_create
    )
    scanner.notes += config.name_problems(cfg.repos, out)
    header = f"Proposed {datetime.date.today().isoformat()} from {worktree}. Edit freely."
    records.write_atomic(out, config.render(cfg, header))
    for line in [out, *unique(scanner.notes)]:
        print(line)


def checkout_problem(path):
    checkout = f"main checkout {path}"
    if not os.path.isdir(path):
        return config.DOES_NOT_EXIST.format(checkout)
    return "" if gitutil.common_dir(path) else config.NOT_A_CHECKOUT.format(checkout)


def write(config_path):
    if not os.path.exists(config_path):
        sys.exit(config.DOES_NOT_EXIST.format(config_path))
    text = read_text(config_path)
    missing = config.missing_sections(text)
    if missing:
        sys.exit(f"{config_path} does not parse: no " + ", ".join(f"## {section}" for section in missing) + " section")
    repos = config.load(config_path).repos
    bad = [problem for repo in repos if (problem := checkout_problem(repo.checkout))]
    if bad:
        sys.exit("; ".join(bad) + f"; fix or remove its row in {config_path}")
    dest = config.path()
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    records.write_atomic(dest, text)
    print(dest)


def main():
    parser = argparse.ArgumentParser(
        description=f"Propose the per-user clerk-dev config from a scan, and write it once confirmed, at {config.DEFAULT_PATH} or ${config.ENV}."
    )
    subparsers = parser.add_subparsers(dest="cmd", required=True)
    scan_parser = subparsers.add_parser("scan", help="write a proposed config to --out; print its path, then one note per line")
    scan_parser.add_argument("worktree")
    scan_parser.add_argument("--root", action="append", default=[], help="another search root, walked three levels down")
    scan_parser.add_argument("--path", action="append", default=[], help="a path anywhere inside a repository to register")
    scan_parser.add_argument("--out", required=True)
    write_parser = subparsers.add_parser("write", help="check a proposal and write it as the config")
    write_parser.add_argument("file")
    args = parser.parse_args()
    if args.cmd == "scan":
        scan(args.worktree, args.root, args.path, args.out)
    else:
        write(args.file)


if __name__ == "__main__":
    main()
