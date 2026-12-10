---
name: checkpoint
description: Write down everything this conversation settled that is not yet in a file (decisions, guidance, ideas parked in the backlog, answers to design questions, built handoffs, follow-ups owed elsewhere filed in their repository's backlog, scope changes), then say whether it is safe to clear the conversation. Use when the user says "checkpoint", "wrap up", "save where we are", "before I clear", "is it safe to clear", "I'm going to clear", or similar.
allowed-tools:
  - Bash(python3 *)
  - Bash(git diff *)
  - Bash(git log *)
  - Bash(git rev-parse *)
  - Bash(git show *)
  - Bash(git status *)
  - Read
  - Write
  - Edit
  - Grep
  - Glob
  - Agent
---

# Checkpoint

When talking to the user, follow "Talking to the user" in `skills/review/tracking.md`: the feature first, the bookkeeping last or not at all, a choice opening with its situation and a worked example, and ids named: every id (DEC-x7qa, BUILD-9bz3, BL-k3f9, PASS-7qm2, F-k3f9) is said in its short form with a gloss of what it is on its first mention in each message, including in relayed subagent reports, list items, and labels; get the short form and the gloss with `records.py names`.

The plugin keeps its state in files, so a cleared conversation loses only what
was settled in it and never written down. A checkpoint finds that and writes
it, in the places the other skills would have, then says whether clearing is
safe. It records what was settled; it decides nothing new.

`records.py`, `build.py`, `passes.py`, and `backlog.py` below are in
`${CLAUDE_PLUGIN_ROOT}/scripts/`.

## 1. Find what is not written down

Read back over this conversation since the start or the last checkpoint, and
list each thing that was settled but has no file yet:

- **Decisions**: a choice made between options. A `decision` record (the
  `feature` skill, which also says when it supersedes and restates an earlier
  record), or an edit to a record written earlier in this session.
- **Guidance**: a rule the user gave beyond one case, or anything they wrote
  as `guidance: ...`. Recorded as "Guidance from answers" in
  `skills/review/tracking.md` describes, at its scope.
- **Ideas set aside**: "later", "not now", "skip that". Parked with `backlog.py
  add <worktree> "<the idea>" --kind idea`, with why and when, as Parked ideas
  in the `feature` skill describes.
- **Answers to design questions** that are not yet in their check file:
  `items.py set` and `items.py status`, as the `design-check` skill's walk does.
- **Handoffs** built or committed but not in the build log, and
  requirements a commit covered: `build.py add` and `done`, as the
  `building` skill describes. A handoff sent and still running is not
  pending; see step 3.
- **Follow-ups** another repository now owes because of a change here:
  `backlog.py add --kind followup` in that repository's backlog, with its
  contract and need as Follow-ups in `skills/review/tracking.md` describes.
- **Scope**: the branch's purpose widened or narrowed in conversation: a
  dated line in `.clerk-dev/branch-notes.md` Purpose.
- **Brief open items** settled or raised: tick or add them in the brief.

When it is unclear whether something was settled or only discussed, do not
record it: list it in step 4 as open, in the user's words.

## 2. Write them

Write each in its place, following the skill that owns it. Then, when records
changed in this session and the overview is now stale (`records.py
overview-status`), refresh it as the `feature` skill describes, or, when the
user wants to clear right away, say it is stale and leave it for the next
session.

## 3. Check what is in flight

- `git status --short`: uncommitted changes to tracked files. Name them; a
  finished handoff is committed as the `building` skill describes before
  clearing, and anything else is the user's to decide.
- A pull request description drafted in this conversation
  (`.clerk-dev/pr-description.md`, from the `pr-draft` skill) is named like an
  uncommitted file: it is the user's to post or keep editing. A change to it
  that the user asked for and that has no entry in
  draft notes is logged there first, as that skill's Refine step says.
- Subagents still running (a builder, a review, a design check): clearing
  may lose their reports. Wait for them, or say which are running and what to
  do with their results in the next session.
- An open pass or an open handoff: these are in the logs already and survive a
  clear. Write what the next session needs to finish it (what to log, what to
  run next) as its next-step note, replacing the old one: `passes.py note
  <worktree> <pass> "<next steps>"` or `build.py note <worktree> <handoff> "<next
  steps>"`. Status shows the next-step note of every open pass and handoff,
  under Next-step notes, so this is the only place in-flight next steps go; no
  other file takes them.

## 4. Report

In a few lines:

- what was written, one line each, with names ("decision DEC-x7qa, chunk C ships
  the seams as PRs to main ahead of the core chunk"), except backlog items
  filed, which are listed as "Talking to the user" in
  `skills/review/tracking.md` says;
- what is still open and only in this conversation, if anything;
- what is in flight, with the next-step notes just written;
- **safe to clear** or **not yet, because ...**;
- what to ask after clearing to pick up: "where are we on the implementation"
  or "where are we on the design", as fits. Next steps that belong to no open
  pass or handoff are not written down: status reports its own, so name only
  what it already reports.

## Closing checkpoint

Other skills run this without being asked when a unit of work closes, since
that is where the user is most likely to clear: a milestone completes, a pass
reports its check, a design-check walk ends, a deliberation the user brought
directly is recorded, the triage queues are empty, the follow-ups are worked
through. Run steps 1 to 3 as above, with these differences:

- Start from the last checkpoint or the start of the unit, whichever is later.
- Write only what was settled; never ask about what was only discussed, and
  leave the overview stale rather than refresh it.
- Report in one line after the skill's own report: "Checkpointed: <what was
  written, names only>. Safe to clear." or "Not safe to clear yet: <why>."
  When nothing needed writing and nothing is in flight, say only "Safe to
  clear."

Run it once per unit; when one skill's unit closes inside another's (a
deliberation inside a triage discussion), the outer skill's closing runs it.
