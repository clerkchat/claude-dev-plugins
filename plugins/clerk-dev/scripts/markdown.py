"""Readers for the Markdown the plugin keeps: tables, list items, headings."""
import re

def table_cells(line): return [cell.strip() for cell in line.strip().strip("|").split("|")]

def table_separator(cells): return all(set(cell) <= set("-: ") for cell in cells)

def table_rows(text):
    rows, head = [], None
    for line in text.splitlines():
        if not line.lstrip().startswith("|"): head = None; continue
        cells = table_cells(line)
        if head is None: head = cells
        elif not table_separator(cells): rows.append(dict(zip(head, cells)))
    return rows

LIST_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+")

def headings(text, marker):
    parts = re.split(rf"^{marker} (.+?)[ \t]*$", text, flags=re.M)
    return list(zip(parts[1::2], (body.strip() for body in parts[2::2])))
