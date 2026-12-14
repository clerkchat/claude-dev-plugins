"""A store: a directory of one Markdown file per item, named by the item's local id (BL-k3f9xa2.md)."""

import os, re
from typing import NamedTuple
import ids
from markdown_text import parse, render


class ItemFiles(NamedTuple):
    """The ids of a store's items are of one kind and one home, and repo and
    branch are the home's slots in the ids it writes. A store whose slots are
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


class Read(NamedTuple):
    items: list
    problems: list


def id_of(store, number):
    if store.home == ids.WORKTREE:
        return ids.worktree_id(store.repo, store.branch, store.kind, number)
    return ids.repository_id(store.repo, store.kind, number)


def item_path(store, canonical):
    return os.path.join(store.dir, f"{ids.local(canonical)}.md")


def md_files(directory):
    """The .md file names of a directory, sorted; none when it is missing."""
    return sorted(filename for filename in os.listdir(directory) if filename.endswith(".md")) if directory and os.path.isdir(directory) else []


def file_ids(store):
    """The ids a store's file names give, without reading a file."""
    return [id_of(store, match["number"]) for match in map(store.file_pattern.fullmatch, md_files(store.dir)) if match]


def read_item(path):
    try:
        meta, body = parse(path)
    except (OSError, UnicodeDecodeError) as e:
        return {"path": path, "unreadable": type(e).__name__}
    return {**meta, "body": body}


def is_id_of_file(store, number, header_id):
    parsed = ids.parse(header_id)
    if not parsed or (parsed.home, parsed.kind, parsed.number, parsed.parts) != (store.home, store.kind, number, ()):
        return False
    return not store.repo or (parsed.repo, parsed.branch) == (store.repo, store.branch)


def id_a_name_gives(store, number):
    return id_of(store, number) if store.repo else f"a {store.home} id that ends in {store.kind}-{number}"


def item_problem(store, item):
    """Why a file of a store is not read as an item, or None when it is."""
    filename = os.path.basename(item["path"])
    match = store.file_pattern.fullmatch(filename)
    left_out = f"it is left out of {store.label}"
    if item.get("unreadable"):
        return f"{filename} in {store.dir} cannot be read ({item['unreadable']}); {left_out}"
    if not match:
        return f"{filename} in {store.dir} is not named {store.kind}-<number>.md, so it is not an item; {left_out}"
    if not is_id_of_file(store, match["number"], item.get("id")):
        return (
            f"{filename} in {store.dir} has the id {item.get('id') or 'none'}, not {id_a_name_gives(store, match['number'])}, the id its name gives; {left_out}"
        )
    if not ids.is_created(item.get("created")):
        return f"{ids.no_created_time(f'{filename} in {store.dir}', f'in {store.label}')}; {left_out}"
    return None


def found(store, canonical):
    """(the item of a store that a canonical id names, None), or (None, why it is not there)."""
    path = item_path(store, canonical)
    item = read_item(path) if os.path.exists(path) else None
    problem = item_problem(store, item) if item else None
    if problem:
        return None, problem
    if not item or item["id"] != canonical:
        return None, f"{canonical} not found in {store.dir}"
    return item, None


def read(store):
    """A store's items in order, and one line for each other .md file there saying what is wrong with it."""
    items, problems = [], []
    for filename in md_files(store.dir):
        path = os.path.join(store.dir, filename)
        item = read_item(path) if store.file_pattern.fullmatch(filename) else {"path": path}
        problem = item_problem(store, item)
        if problem:
            problems.append(problem)
        else:
            items.append(item)
    return Read(sorted(items, key=lambda item: ids.order(item["created"], item["id"])), problems)


def create(store, meta, body, fields):
    """Write a new item under a new random number: (its id, None), or (None, why
    nothing was written) when that number's file exists. The id is built before
    the directory is made, so slots that build no id leave nothing behind."""
    meta.update(id=id_of(store, ids.new_number()), created=ids.created())
    os.makedirs(store.dir, exist_ok=True)
    path = item_path(store, meta["id"])
    try:
        file_descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return None, f"{path} already exists, so {meta['id']} was not written to {store.label}; run the command again for a new number"
    with os.fdopen(file_descriptor, "w", encoding="utf-8") as f:
        f.write(render(meta, f"\n# {meta['id']}. {meta['title']}\n{body}", fields))
    return meta["id"], None
