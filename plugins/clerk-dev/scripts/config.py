#!/usr/bin/env python3
import argparse, os, re, sys
from typing import NamedTuple
import gitutil, ids, markdown_text

ENV = "CLERK_DEV_CONFIG"
DEFAULT_PATH = os.path.join("~", ".claude", "clerk-dev", "local.md")
SEARCH_ROOTS, REPOSITORIES, WORKTREES = "Search roots", "Repositories", "Worktrees"
NAME, CHECKOUT, MAIN = "Name", "Main checkout", "Main branch"
PATTERN, AFTER_CREATE = "Pattern", "After create"
DEFAULT_PATTERN = "<repo parent>/<branch>"
TITLE = "# clerk-dev config"
MISSING = "No clerk-dev config at {}; run the clerk-dev:setup skill to create it"
UNLISTED = "{worktree} has no row in the clerk-dev config at {config}; run the clerk-dev:setup skill to add its repository"
NOT_A_REPOSITORY = "{} is not in a git repository"
DOES_NOT_EXIST = "{} does not exist"
NOT_A_CHECKOUT = "{} is not a git checkout"
SHARED_CHECKOUT = "{first} ({first_checkout}) and {second} ({second_checkout}) share one git repository in {config}; list each repository once"
NAME_RULE = "ASCII letters, digits, _, . and -"


class Repo(NamedTuple):
    name: str
    checkout: str
    main: str


class Config(NamedTuple):
    search_roots: list[str]
    repos: list[Repo]
    pattern: str
    after_create: str


EMPTY = Config([], [], "", "")


def path():
    return os.path.expanduser(os.environ.get(ENV) or DEFAULT_PATH)


def list_items(text):
    return [markdown_text.LIST_RE.sub("", line).strip() for line in text.splitlines() if markdown_text.LIST_RE.match(line)]


def labeled_line(text, label):
    match = re.search(rf"^{re.escape(label)}:[ \t]*(.*?)[ \t]*$", text, re.M)
    return match.group(1) if match else ""


def repo_rows(text):
    return [Repo(row.get(NAME, ""), row[CHECKOUT], row.get(MAIN, "")) for row in markdown_text.table_rows(text) if row.get(CHECKOUT)]


def sections_of(text):
    return dict(markdown_text.headings(text, "##"))


def missing_sections(text):
    found = sections_of(text)
    return [section for section in (SEARCH_ROOTS, REPOSITORIES, WORKTREES) if section not in found]


def parse(text):
    sections = sections_of(text)
    worktrees = sections.get(WORKTREES, "")
    return Config(
        list_items(sections.get(SEARCH_ROOTS, "")),
        repo_rows(sections.get(REPOSITORIES, "")),
        labeled_line(worktrees, PATTERN),
        labeled_line(worktrees, AFTER_CREATE),
    )


def expanded(cfg):
    return cfg._replace(
        search_roots=[os.path.expanduser(root) for root in cfg.search_roots],
        repos=[repo._replace(checkout=os.path.expanduser(repo.checkout)) for repo in cfg.repos],
    )


def is_valid_name(name):
    return bool(re.fullmatch(ids.REPO_NAME, name))


def invalid_name_problem(repo, config_path):
    if not repo.name:
        return f"the row for {repo.checkout} in {config_path} has no {NAME}; give it one"
    return f'{NAME} "{repo.name}" of the row for {repo.checkout} in {config_path} may use only {NAME_RULE}; fix the {NAME}'


def name_problems(repos, config_path):
    invalid = [invalid_name_problem(repo, config_path) for repo in repos if not is_valid_name(repo.name)]
    shared = [
        f"{NAME} {name} is on more than one row ({', '.join(checkouts)}) in {config_path}; give each repository its own name"
        for name, checkouts in shared_names(repos).items()
    ]
    return invalid + shared


def read_raw(config_path):
    if not os.path.exists(config_path):
        return EMPTY
    with open(config_path, encoding="utf-8") as config_file:
        return parse(config_file.read())


def load(config_path=None):
    config_path = config_path or path()
    cfg = read_raw(config_path)
    if problems := name_problems(cfg.repos, config_path):
        sys.exit(problems[0])
    return expanded(cfg)


def table(head, rows):
    widths = [max(len(cell) for cell in col) for col in zip(head, *rows)]
    line = lambda cells: "| " + " | ".join(cell.ljust(width) for cell, width in zip(cells, widths)) + " |"
    return [line(head), line(["-" * width for width in widths]), *map(line, rows)]


def render(cfg, header):
    return "\n".join(
        [
            TITLE,
            "",
            header,
            "",
            f"## {SEARCH_ROOTS}",
            "",
            *(f"- {root}" for root in cfg.search_roots),
            "",
            f"## {REPOSITORIES}",
            "",
            *table([NAME, CHECKOUT, MAIN], [list(repo) for repo in cfg.repos]),
            "",
            f"## {WORKTREES}",
            "",
            f"{PATTERN}: {cfg.pattern}".rstrip(),
            f"{AFTER_CREATE}: {cfg.after_create}".rstrip(),
            "",
        ]
    )


def by_name(cfg, name):
    return next((repo for repo in cfg.repos if repo.name == name), None)


def missing_problem():
    return "" if os.path.exists(path()) else MISSING.format(path())


def required():
    if problem := missing_problem():
        sys.exit(problem)
    return load()


def registered_or_exit(name, where=None):
    repo = by_name(required(), name)
    if not repo:
        sys.exit(f"repository {name} is not in {where or path()}")
    if not gitutil.common_dir(repo.checkout):
        sys.exit(NOT_A_CHECKOUT.format(f"{repo.checkout}, the main checkout of {name} in {path()},"))
    return repo


def shared_names(repos):
    checkouts = {}
    for repo in repos:
        checkouts.setdefault(repo.name, []).append(repo.checkout)
    return {name: paths for name, paths in checkouts.items() if len(paths) > 1}


def is_bare(common):
    return gitutil.git(common, "rev-parse", "--is-bare-repository") == "true"


def checkout_of(common):
    return common if is_bare(common) else os.path.dirname(common)


def owns(repo, real_common):
    common = gitutil.common_dir(repo.checkout)
    return bool(common) and os.path.realpath(common) == real_common


def owners(cfg, common):
    real = os.path.realpath(common)
    return [repo for repo in cfg.repos if owns(repo, real)]


def by_common_dir(cfg, common):
    return next(iter(owners(cfg, common)), None)


def repo_or_problem(worktree):
    where = os.path.abspath(worktree)
    if not os.path.exists(where):
        return None, DOES_NOT_EXIST.format(where)
    common = gitutil.common_dir(worktree)
    if not common:
        return None, NOT_A_REPOSITORY.format(where)
    if problem := missing_problem():
        return None, problem
    rows = owners(load(), common)
    if len(rows) > 1:
        first, second = rows[:2]
        return None, SHARED_CHECKOUT.format(first=first.name, first_checkout=first.checkout, second=second.name, second_checkout=second.checkout, config=path())
    return (rows[0], "") if rows else (None, UNLISTED.format(worktree=where, config=path()))


def repo_of(worktree):
    repo, problem = repo_or_problem(worktree)
    if problem:
        sys.exit(problem)
    return repo


def repo_line(repo):
    return f"repository: {repo.name} {repo.checkout}" + (f" (main branch {repo.main})" if repo.main else "")


def show(cfg):
    lines = [f"search root: {root}" for root in cfg.search_roots] + [repo_line(repo) for repo in cfg.repos]
    if cfg.pattern:
        lines.append(f"pattern: {cfg.pattern}")
    if cfg.after_create:
        lines.append(f"after create: {cfg.after_create}")
    return lines


def main():
    parser = argparse.ArgumentParser(description=f"The per-user clerk-dev config, {DEFAULT_PATH} or ${ENV}.")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show", help="what the reader sees, one line per search root, repository, and Worktrees line")
    sub.add_parser("path", help="the config file's path")
    sub.add_parser("name", help="the Name of the row whose main checkout shares WORKTREE's git common directory").add_argument("worktree")
    args = parser.parse_args()
    if args.cmd == "path":
        print(path())
    elif args.cmd == "name":
        print(repo_of(args.worktree).name)
    else:
        for line in show(load()):
            print(line)


if __name__ == "__main__":
    main()
