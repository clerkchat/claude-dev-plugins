"""Readers and writers for the Markdown the plugin keeps: headers, tables, list items, headings."""

import re
from atomic_files import read_text


UNESCAPED_PIPE_RE = re.compile(r"(?<!\\)\|")


def comma_list(text):
    return [name.strip() for name in (text or "").split(",") if name.strip()]


def count_of(amount):
    return amount if isinstance(amount, int) else len(amount)


def plural_s(amount):
    return "" if count_of(amount) == 1 else "s"


def plural(amount, word, say=str, form=None):
    """'3 words' for a count or a sized value; form is the irregular plural."""
    count = count_of(amount)
    return f"{say(count)} {word if count == 1 else form or word + 's'}"


def table_cell(text):
    return text.replace("|", "\\|")


def table_cells(line):
    inner = line.strip().removeprefix("|")
    if inner.endswith("|") and not inner.endswith("\\|"):
        inner = inner[:-1]
    return [cell.strip().replace("\\|", "|") for cell in UNESCAPED_PIPE_RE.split(inner)]


def table_separator(cells):
    return all(set(cell) <= set("-: ") for cell in cells)


def table(head, rows):
    """Pipe table with padded columns, the way common formatters align it, so a
    resave with a formatter changes nothing. Pipes inside a cell are escaped."""
    head, rows = [table_cell(cell) for cell in head], [[table_cell(cell) for cell in row] for row in rows]
    widths = [max(3, *map(len, column)) for column in zip(head, *rows)]

    def line(cells):
        return "| " + " | ".join(cell.ljust(width) for cell, width in zip(cells, widths)) + " |"

    return [line(head), line(["-" * width for width in widths]), *map(line, rows)]


def table_rows(text):
    rows, head = [], None
    for line in text.splitlines():
        if not line.lstrip().startswith("|"):
            head = None
            continue
        cells = table_cells(line)
        if head is None:
            head = cells
        elif not table_separator(cells):
            rows.append(dict(zip(head, cells)))
    return rows


LIST_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+")


def headings(text, marker):
    parts = re.split(rf"^{marker} (.+?)[ \t]*$", text, flags=re.M)
    return list(zip(parts[1::2], (body.strip() for body in parts[2::2])))


def heading_line(heading, level=2):
    return rf"^{'#' * level} {re.escape(heading)}[ \t]*$"


def has_section(text, heading, level=2):
    return re.search(heading_line(heading, level), text, re.M) is not None


def _section_match(text, heading, level):
    return re.search(rf"{heading_line(heading, level)}(?:\n|\Z)(.*?)(?=^#{{2,{level}}} |\Z)", text, re.S | re.M)


def section(text, heading, level=2):
    match = _section_match(text, heading, level)
    return match.group(1) if match else ""


def append_to_section(text, heading, line, level=2):
    """The text with line added at the end of the section's body; the text unchanged when it has no such section."""
    match = _section_match(text, heading, level)
    if not match:
        return text
    head, body, rest = text[: match.start(1)], match.group(1).rstrip(), text[match.end(1) :]
    lines = "".join(f"{part}\n" for part in (body, line) if part)
    return (head if head.endswith("\n") else head + "\n") + lines + (f"\n{rest}" if rest else "")


def body_section(body, heading):
    return section(body, heading).strip()


def parse(path):
    text = read_text(path)
    match = re.match(r"^---\n(.*?)\n---\n?", text, re.S)
    meta = {}
    if match:
        for line in match.group(1).splitlines():
            key, _, value = line.partition(":")
            if key.strip():
                meta[key.strip()] = value.strip()
    meta["path"] = path
    return meta, text[match.end() :] if match else text


def header_value(value):
    """value on one line, its line breaks folded into spaces, since parse reads each header line as a field."""
    return " ".join(str(value).splitlines())


def render(meta, body, fields):
    head = "".join(f"{field}: {header_value(meta[field])}\n" for field in fields if meta.get(field))
    return f"---\n{head}---\n{body}"
