"""A store: a directory of one Markdown file per item, named by the item's local id (BL-k3f9xa2.md)."""

import os, re
from typing import Callable, NamedTuple
import ids, records


class Store(NamedTuple):
    """id_of builds an item's id from its number. A store with a home holds every
    id of that home and its kind, whatever repository and branch the id names: read
    takes its ids from the files' headers and only create calls id_of, so file_ids,
    which reads no header, is not for it."""

    kind: str
    dir: str
    id_of: Callable[[str], str]
    label: str
    home: str = ""

    @property
    def file_pattern(self):
        return re.compile(rf"{self.kind}-(?P<number>{ids.NUMBER})\.md")


class Read(NamedTuple):
    items: list
    problems: list


def item_path(store, canonical):
    return os.path.join(store.dir, f"{ids.local(canonical)}.md")


def file_names(store):
    return sorted(filename for filename in os.listdir(store.dir) if filename.endswith(".md")) if store.dir and os.path.isdir(store.dir) else []


def file_ids(store):
    """The ids a store's file names give, without reading a file."""
    return [store.id_of(match["number"]) for match in map(store.file_pattern.fullmatch, file_names(store)) if match]


def read_item(path):
    try:
        meta, body = records.parse(path)
    except (OSError, UnicodeDecodeError) as e:
        return {"path": path, "unreadable": type(e).__name__}
    return {**meta, "body": body}


def is_id_of_file(store, number, header_id):
    if not store.home:
        return header_id == store.id_of(number)
    parsed = ids.parse(header_id)
    return bool(parsed) and (parsed.home, parsed.kind, parsed.number, parsed.parts) == (store.home, store.kind, number, ())


def id_a_name_gives(store, number):
    return f"a {store.home} id that ends in {store.kind}-{number}" if store.home else store.id_of(number)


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
        return f"{filename} in {store.dir} has no created time in the form {records.CREATED_FORM}, so it has no place in {store.label}; {left_out}"
    return None


def read(store):
    """A store's items in order, and one line for each other .md file there saying what is wrong with it."""
    found, problems = [], []
    for filename in file_names(store):
        path = os.path.join(store.dir, filename)
        item = read_item(path) if store.file_pattern.fullmatch(filename) else {"path": path}
        problem = item_problem(store, item)
        if problem:
            problems.append(problem)
        else:
            found.append(item)
    return Read(sorted(found, key=lambda item: records.order(item["created"], item["id"])), problems)


def create(store, meta, body, fields):
    """Write a new item under a new random number and return its id; raises FileExistsError, writing nothing, when that number's file exists.
    The id is built before the directory is made, so an id_of that exits leaves nothing behind."""
    meta.update(id=store.id_of(ids.new_number()), created=ids.created())
    os.makedirs(store.dir, exist_ok=True)
    file_descriptor = os.open(item_path(store, meta["id"]), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    with os.fdopen(file_descriptor, "w", encoding="utf-8") as f:
        f.write(records.render(meta, f"\n# {meta['id']}. {meta['title']}\n{body}", fields))
    return meta["id"]
