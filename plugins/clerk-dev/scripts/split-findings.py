#!/usr/bin/env python3
"""Split a merged findings file by finding id.

Usage: split-findings.py MERGED --keep 3,7,12 -o KEPT [--rest REST]

Writes the findings whose ids are listed to KEPT, and the others to REST
when given, each as a findings file the other scripts read (the header and
one `findings` block). Ids and entry text are kept as they are. The final
pass uses it to append only the findings that meet the final bar.
"""
import argparse, re

def chunks(text):
    block = re.search(r"^```\s*findings\s*\n(.*?)^```\s*$", text, re.S | re.M)
    header = text[: block.start()] if block else text
    body = block.group(1) if block else ""
    parts = re.split(r"(?m)^(?=- id: \d+)", body)
    out = {}
    for part in parts:
        match = re.match(r"^- id: (\d+)", part)
        if match: out[int(match.group(1))] = part.rstrip("\n")
    return header, out

def write(path, header, entries):
    with open(path, "w", encoding="utf-8") as f:
        f.write(header.rstrip("\n") + "\n\n```findings\n" + "\n\n".join(entries) + "\n```\n")

def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("merged"); parser.add_argument("--keep", default=""); parser.add_argument("-o", required=True); parser.add_argument("--rest")
    args = parser.parse_args()
    keep = {int(digits) for digits in re.findall(r"\d+", args.keep)}
    header, byid = chunks(open(args.merged, encoding="utf-8").read())
    write(args.o, header, [byid[number] for number in sorted(byid) if number in keep])
    if args.rest: write(args.rest, header, [byid[number] for number in sorted(byid) if number not in keep])
    print(f"kept {sum(1 for number in byid if number in keep)} of {len(byid)}")

if __name__ == "__main__":
    main()
