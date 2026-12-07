"""Readers for the Markdown the plugin keeps: tables, list items, headings."""

import re


def table_cells(line):
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def table_separator(cells):
    return all(set(cell) <= set("-: ") for cell in cells)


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


def section(text, heading, level=2):
    match = re.search(rf"{heading_line(heading, level)}\n(.*?)(?=^#{{2,{level}}} |\Z)", text, re.S | re.M)
    return match.group(1) if match else ""


def body_section(body, heading):
    return section(body, heading).strip()
