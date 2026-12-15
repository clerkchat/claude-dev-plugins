#!/usr/bin/env python3
"""Print a background subagent's final reply from its task output file.

The Agent tool returns an `output_file` for each background agent: its
transcript as JSON lines. Reading that file into the session would flood it;
this prints only the reply, so a raw file can be written without copying the
reply by hand.

Usage:
  agent-reply.py OUTPUT_FILE [--out PATH] [--header "line" ...]

The reply is the agent's last hand-back message when it made one, else the text
of its last assistant message. With --out, it is written there (directories
created) under the header lines, and the path and size are printed instead.
Exits 1 when the file has no reply yet.
"""

import argparse, json, os, sys
from atomic_files import read_text, write_text


def reply(path):
    last_text, handback = None, None
    for line in read_text(path).split("\n"):
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") != "assistant":
            continue
        for block in (event.get("message") or {}).get("content") or []:
            if block.get("type") == "text" and block.get("text", "").strip():
                last_text = block["text"]
            elif block.get("type") == "tool_use" and block.get("name") == "SubagentHandback":
                handback = (block.get("input") or {}).get("message") or handback
    return handback or last_text


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output_file")
    parser.add_argument("--out")
    parser.add_argument("--header", action="append", default=[])
    args = parser.parse_args()
    text = reply(args.output_file)
    if not text:
        sys.exit(f"no reply in {args.output_file} yet")
    if not args.out:
        print(text)
        return
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    body = ("\n".join(args.header) + "\n\n" if args.header else "") + text.rstrip("\n") + "\n"
    write_text(args.out, body)
    print(f"{args.out} ({len(body):,} bytes)")


if __name__ == "__main__":
    main()
