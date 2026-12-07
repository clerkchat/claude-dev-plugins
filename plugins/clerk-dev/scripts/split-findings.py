#!/usr/bin/env python3
"""Split a merged findings file by finding id.

Usage: split-findings.py MERGED --keep 3,7,12 -o KEPT [--rest REST]

Writes the findings whose ids are listed to KEPT, and the others to REST
when given, each as a findings file the other scripts read (the header and
one `findings` block). Ids and entry text are kept as they are. The final
pass uses it to append only the findings that meet the final bar.
"""

import argparse, re
from records import load_script

mf = load_script("merge-findings.py")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("merged")
    parser.add_argument("--keep", default="")
    parser.add_argument("-o", required=True)
    parser.add_argument("--rest")
    args = parser.parse_args()
    keep = {int(digits) for digits in re.findall(r"\d+", args.keep)}
    header, byid = mf.read_entries(args.merged)
    mf.write_entries(args.o, header, {mid: entry for mid, entry in byid.items() if mid in keep})
    if args.rest:
        mf.write_entries(args.rest, header, {mid: entry for mid, entry in byid.items() if mid not in keep})
    print(f"kept {sum(1 for mid in byid if mid in keep)} of {len(byid)}")


if __name__ == "__main__":
    main()
