#!/usr/bin/env python3
"""Write a verify file per finding from a batched verifier's saved reply.

Usage: split-verdicts.py RUN [BATCH_FILE ...] [--out DIR]

A batch file, <run>/verify-batches/<n>.md, holds a header (the lines before
the first blank line) whose `findings:` line lists the merged ids the batch
was given, then the reply, with one block per id:

  id: 9 | verdict: adjusted | confidence: 55 | severity: minor | note: <why>

For each valid block it writes <run>/verify/<merged id>.md: the block without
its `id:` field, then `model: <model>  batch: verify-batches/<n>.md`. A block
is valid when its id is listed in the header, the id is answered once, its
verdict is confirmed, adjusted, or rejected, and its confidence is a number
from 0 to 100. Other reply text is ignored. An existing verify file is never
overwritten. With no BATCH_FILE it splits every batch file of the run. --out
writes the verify files into DIR instead, leaving the run untouched. A block
may be set as a bulleted or numbered list item or in backticks; a note's text never stands in for a
missing verdict or confidence.

Prints one line per batch file and the ids left with no verify file. Exits 1
when an id a batch file lists has no verify file afterwards, or when a batch
file has no `findings:` line listing a merged id, from which nothing is
written.
"""

import argparse, collections, os, re, sys
import run_files as rf

VERDICTS = ("confirmed", "adjusted", "rejected")
FINDINGS_LINE = re.compile(r"^findings:(.*)$", re.M)
WRAPPED_BLOCK = re.compile(r"^\s*(?:(?:[-*]|\d+\.)\s+)?(`?)(.*?)\1\s*$")
NOTE_FIELD = re.compile(r"\|?\s*note:.*$")

Batch = collections.namedtuple("Batch", "model findings blocks")


def is_valid(block):
    fields = NOTE_FIELD.sub("", block)
    confidence = rf.verdict_field(fields, "confidence")
    return rf.verdict_field(fields, "verdict").lower() in VERDICTS and confidence.isdigit() and int(confidence) <= 100


def unwrapped(line):
    return WRAPPED_BLOCK.match(line).group(2)


def answers(reply):
    blocks = collections.defaultdict(list)
    for line in reply.split("\n"):
        match = rf.VERDICT_LINE.match(unwrapped(line))
        if match:
            blocks[int(match.group(1))].append(match.group(2).strip())
    return blocks


def read_batch(batch_file):
    header, _, reply = rf.read_text(batch_file).partition("\n\n")
    listed = FINDINGS_LINE.search(header)
    findings = list(dict.fromkeys(int(digits) for digits in re.findall(r"\d+", listed.group(1)))) if listed else []
    if not findings:
        return None
    model = re.search(r"^model:\s*(\S+)", header, re.M)
    valid = {merged_id: found[0] for merged_id, found in answers(reply).items() if merged_id in findings and len(found) == 1 and is_valid(found[0])}
    return Batch(model.group(1) if model else "unknown", findings, valid)


def split(run, batch_file, out):
    name = os.path.relpath(batch_file, run)
    batch = read_batch(batch_file)
    if batch is None:
        print(f"{name}: no merged ids on a findings: line in its header, nothing written")
        return False
    written = 0
    for merged_id, block in batch.blocks.items():
        path = rf.verify_file(out, merged_id)
        if not os.path.exists(path):
            rf.write_text(path, f"{block}\nmodel: {batch.model}  batch: {name}\n")
            written += 1
    print(f"{name}: wrote {written} of {len(batch.findings)} verdicts")
    unanswered = [merged_id for merged_id in batch.findings if not os.path.exists(rf.verify_file(out, merged_id))]
    if unanswered:
        print("no verdict for: " + ", ".join(map(str, unanswered)))
    return not unanswered


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("run")
    parser.add_argument("batch_files", nargs="*", metavar="BATCH_FILE")
    parser.add_argument("--out", metavar="DIR")
    args = parser.parse_args()
    out = args.out or rf.verify_dir(args.run)
    complete = [split(args.run, batch_file, out) for batch_file in args.batch_files or rf.batch_paths(args.run)]
    sys.exit(0 if all(complete) else 1)


if __name__ == "__main__":
    main()
