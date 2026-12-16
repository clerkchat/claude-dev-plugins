"""The deferred list (paths.py deferred): its item fields, reading and writing, and adding an item."""

import datetime
from record_files import in_order
import ids, items

EXTRAS = ("Path", "Open", "Revisit")
FIELDS = ("From", *EXTRAS, "Created", "Added", "Instruction", "Status", "Outcome")

HEADER = """# Deferred

Known gaps with a path chosen for now. Kept by the plugin; ticking boxes by
hand is fine. Each item says where it came from, what was done for now (Path),
what is left (Open), and when to look again (Revisit). Close one as fixed with a
commit, or wont-fix with a reason.

"""


def read(path):
    deferred_items = in_order(path, items.read(path, list(FIELDS)), lambda item: item["fields"].get("Created"))
    for item in deferred_items:
        fields = item["fields"]
        item["meta"] = [f"{field}: {fields[field]}" for field in FIELDS if fields.get(field)]
    return deferred_items


def write(path, deferred_items):
    items.write(path, deferred_items, HEADER, order=FIELDS)


def add(deferred_items, iid, text, source, instruction_value=None, note=None, **extra):
    fields = {
        "From": source,
        **{k: extra.get(k) or "" for k in EXTRAS},
        "Created": ids.created(),
        "Added": datetime.date.today().isoformat(),
        "Status": "open",
    }
    item = {"done": False, "id": iid, "text": text.rstrip(".") + ".", "fields": {k: v for k, v in fields.items() if v}, "order": []}
    if instruction_value:
        items.set_instruction(item, instruction_value, note)
    deferred_items.append(item)
