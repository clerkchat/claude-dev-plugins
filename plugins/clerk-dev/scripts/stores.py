"""Item files: a directory of one Markdown file per item, named by the item's local id (BL-k3f9xa2.md)."""

import os, re, tempfile
from typing import NamedTuple
import ids
from markdown_text import parse, render


class ItemFiles(NamedTuple):
    """The ids of the items of item files are of one kind and one home, and repo and
    branch are the home's slots in the ids it writes. Item files whose slots are
    blank holds every id of its home and kind, whatever repository and branch the
    id names: read takes its ids from the files' headers and only create needs
    the slots, so file_ids, which reads no header, is not for it."""

    kind: str
    dir: str
    label: str
    home: str
    repo: str = ""
    branch: str = ""

    @property
    def file_pattern(self):
        return re.compile(rf"{self.kind}-(?P<number>{ids.NUMBER})\.md")


def item_files(kind, directory, label, home, repo="", branch=""):
    """The files of one kind in a directory; only a worktree's home has a branch slot."""
    return ItemFiles(kind, directory, label, home, repo, branch if home == ids.WORKTREE else "")


class Read(NamedTuple):
    items: list
    problems: list


def id_of(files, number):
    if files.home == ids.WORKTREE:
        return ids.worktree_id(files.repo, files.branch, files.kind, number)
    return ids.repository_id(files.repo, files.kind, number)


def item_path(files, canonical):
    return os.path.join(files.dir, f"{ids.local(canonical)}.md")


def md_files(directory):
    """The .md file names of a directory, sorted; none when it is missing."""
    return sorted(filename for filename in os.listdir(directory) if filename.endswith(".md")) if directory and os.path.isdir(directory) else []


def file_ids(files):
    """The ids the file names of item files give, without reading a file."""
    return [id_of(files, match["number"]) for match in map(files.file_pattern.fullmatch, md_files(files.dir)) if match]


def read_item(path):
    try:
        meta, body = parse(path)
    except (OSError, UnicodeDecodeError) as e:
        return {"path": path, "unreadable": type(e).__name__}
    return {**meta, "body": body}


def is_id_of_file(files, number, header_id):
    parsed = ids.parse(header_id)
    if not parsed or (parsed.home, parsed.kind, parsed.number, parsed.parts) != (files.home, files.kind, number, ()):
        return False
    return not files.repo or (parsed.repo, parsed.branch) == (files.repo, files.branch)


def id_a_name_gives(files, number):
    return id_of(files, number) if files.repo else f"a {files.home} id that ends in {files.kind}-{number}"


def item_problem(files, item):
    """Why a file of item files is not read as an item, or None when it is."""
    filename = os.path.basename(item["path"])
    match = files.file_pattern.fullmatch(filename)
    left_out = f"it is left out of {files.label}"
    if item.get("unreadable"):
        return f"{filename} in {files.dir} cannot be read ({item['unreadable']}); {left_out}"
    if not match:
        return f"{filename} in {files.dir} is not named {files.kind}-<number>.md, so it is not an item; {left_out}"
    if not is_id_of_file(files, match["number"], item.get("id")):
        return (
            f"{filename} in {files.dir} has the id {item.get('id') or 'none'}, not {id_a_name_gives(files, match['number'])}, the id its name gives; {left_out}"
        )
    if not ids.is_created(item.get("created")):
        return f"{ids.no_created_time(f'{filename} in {files.dir}', f'in {files.label}')}; {left_out}"
    return None


def found(files, canonical):
    """(the item of item files that a canonical id names, None), or (None, why it is not there)."""
    path = item_path(files, canonical)
    item = read_item(path) if os.path.exists(path) else None
    problem = item_problem(files, item) if item else None
    if problem:
        return None, problem
    if not item or item["id"] != canonical:
        return None, f"{canonical} not found in {files.dir}"
    return item, None


def read(files):
    """The items of item files in order, and one line for each other .md file there saying what is wrong with it."""
    items, problems = [], []
    try:
        filenames = md_files(files.dir)
    except OSError as e:
        return Read([], [f"{files.dir} cannot be read ({type(e).__name__}); nothing from it is in {files.label}"])
    for filename in filenames:
        path = os.path.join(files.dir, filename)
        item = read_item(path) if files.file_pattern.fullmatch(filename) else {"path": path}
        problem = item_problem(files, item)
        if problem:
            problems.append(problem)
        else:
            items.append(item)
    return Read(sorted(items, key=lambda item: ids.order(item["created"], item["id"])), problems)


def create(files, meta, body, fields):
    """Write a new item under a new random number: (its id, None), or (None, why
    nothing was written) when that number's file exists. The id is built before
    the directory is made, so slots that build no id leave nothing behind. The
    item is written whole beside its path and then linked to it, so a reader
    never sees it half written and a taken number is never overwritten."""
    meta.update(id=id_of(files, ids.new_number()), created=ids.created())
    os.makedirs(files.dir, exist_ok=True)
    path = item_path(files, meta["id"])
    file_descriptor, partial = tempfile.mkstemp(dir=files.dir, prefix=f".{os.path.basename(path)}.")
    try:
        with os.fdopen(file_descriptor, "w", encoding="utf-8") as f:
            f.write(render(meta, f"\n# {meta['id']}. {meta['title']}\n{body}", fields))
        os.link(partial, path)
    except FileExistsError:
        return None, f"{path} already exists, so {meta['id']} was not written to {files.label}; run the command again for a new number"
    finally:
        os.remove(partial)
    return meta["id"], None
