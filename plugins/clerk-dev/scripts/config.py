#!/usr/bin/env python3
import argparse, os, re
from typing import NamedTuple
import gitutil, markdown

ENV = "CLERK_DEV_CONFIG"
DEFAULT_PATH = os.path.join("~", ".claude", "clerk-dev", "local.md")
SEARCH_ROOTS, REPOSITORIES, WORKTREES = "Search roots", "Repositories", "Worktrees"
NAME, CHECKOUT, MAIN = "Name", "Main checkout", "Main branch"
PATTERN, AFTER_CREATE = "Pattern", "After create"
DEFAULT_PATTERN = "<repo parent>/<branch>"
TITLE = "# clerk-dev config"
MISSING = "No clerk-dev config at {}; run the config setup to reach other repositories."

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

def path(): return os.path.expanduser(os.environ.get(ENV) or DEFAULT_PATH)

def list_items(text):
    return [markdown.LIST_RE.sub("", line).strip() for line in text.splitlines() if markdown.LIST_RE.match(line)]

def labeled_line(text, label):
    m = re.search(rf"^{re.escape(label)}:[ \t]*(.*?)[ \t]*$", text, re.M)
    return m.group(1) if m else ""

def repo_rows(text):
    return [Repo(r[NAME], r[CHECKOUT], r.get(MAIN, "")) for r in markdown.table_rows(text) if r.get(NAME) and r.get(CHECKOUT)]

def sections_of(text): return dict(markdown.headings(text, "##"))

def missing_sections(text):
    found = sections_of(text)
    return [s for s in (SEARCH_ROOTS, REPOSITORIES, WORKTREES) if s not in found]

def parse(text):
    sections = sections_of(text)
    worktrees = sections.get(WORKTREES, "")
    return Config(list_items(sections.get(SEARCH_ROOTS, "")), repo_rows(sections.get(REPOSITORIES, "")),
                  labeled_line(worktrees, PATTERN), labeled_line(worktrees, AFTER_CREATE))

def expanded(cfg):
    return cfg._replace(search_roots=[os.path.expanduser(root) for root in cfg.search_roots],
                        repos=[r._replace(checkout=os.path.expanduser(r.checkout)) for r in cfg.repos])

def read_raw(p):
    return parse(open(p, encoding="utf-8").read()) if os.path.exists(p) else EMPTY

def load(p=None): return expanded(read_raw(p or path()))

def table(head, rows):
    widths = [max(len(c) for c in col) for col in zip(head, *rows)]
    line = lambda cells: "| " + " | ".join(c.ljust(w) for c, w in zip(cells, widths)) + " |"
    return [line(head), line(["-" * w for w in widths]), *map(line, rows)]

def render(cfg, header):
    return "\n".join([TITLE, "", header, "",
                      f"## {SEARCH_ROOTS}", "", *(f"- {root}" for root in cfg.search_roots), "",
                      f"## {REPOSITORIES}", "", *table([NAME, CHECKOUT, MAIN], [list(r) for r in cfg.repos]), "",
                      f"## {WORKTREES}", "", f"{PATTERN}: {cfg.pattern}".rstrip(), f"{AFTER_CREATE}: {cfg.after_create}".rstrip(), ""])

def by_name(cfg, name): return next((r for r in cfg.repos if r.name == name), None)

def shared_names(repos):
    checkouts = {}
    for r in repos: checkouts.setdefault(r.name, []).append(r.checkout)
    return {name: paths for name, paths in checkouts.items() if len(paths) > 1}

def is_bare(common): return gitutil.git(common, "rev-parse", "--is-bare-repository") == "true"

def checkout_of(common): return common if is_bare(common) else os.path.dirname(common)

def owns(repo, real_common):
    common = gitutil.common_dir(repo.checkout)
    return bool(common) and os.path.realpath(common) == real_common

def by_common_dir(cfg, common):
    real = os.path.realpath(common)
    return next((r for r in cfg.repos if owns(r, real)), None)

def repo_line(r): return f"repository: {r.name} {r.checkout}" + (f" (main branch {r.main})" if r.main else "")

def show(cfg):
    lines = [f"search root: {root}" for root in cfg.search_roots] + [repo_line(r) for r in cfg.repos]
    if cfg.pattern: lines.append(f"pattern: {cfg.pattern}")
    if cfg.after_create: lines.append(f"after create: {cfg.after_create}")
    return lines

def main():
    ap = argparse.ArgumentParser(description=f"The per-user clerk-dev config, {DEFAULT_PATH} or ${ENV}.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show", help="what the reader sees, one line per search root, repository, and Worktrees line")
    sub.add_parser("path", help="the config file's path")
    a = ap.parse_args()
    if a.cmd == "path": print(path())
    else:
        for line in show(load()): print(line)

if __name__ == "__main__": main()
