---
name: pass
description: Write code in focused passes, one value at a time (edge cases, error handling, security, observability, DRY, and so on), each ended by a pass review with only that pass's lenses. Use when the user says "do an edge-cases pass", "make a security pass on this", "pass for observability", "what passes does this need", "guide me through a tests pass", "check the pass", "review the pass", "abandon the pass", or "how are the passes doing". Not for reviewing a whole branch (that is /clerk-dev:review) or fixing review findings (review-fix).
argument-hint: "[<focus> [on <brief> | on <paths>] [guide]] | suggest [<brief>] | check <pass> | abandon <pass> | list | stats"
allowed-tools:
  - Bash(python3 *)
  - Bash(git add *)
  - Bash(git blame *)
  - Bash(git check-ignore *)
  - Bash(git diff *)
  - Bash(git log *)
  - Bash(git merge-base *)
  - Bash(git remote set-head origin --auto)
  - Bash(git rev-parse *)
  - Bash(git show *)
  - Bash(git status *)
  - Bash(git worktree list *)
  - Bash(claude -p *)
  - Read
  - Edit
  - Write
  - Grep
  - Glob
---

# Passes

When talking to the user, follow "Talking to the user" in `skills/review/tracking.md`: the feature first, the bookkeeping last or not at all, a choice opening with its situation and a worked example, and ids named: every id (DEC-x7qa, BUILD-9bz3, BL-k3f9, PASS-7qm2, F-k3f9) is said in its short form with a gloss of what it is on its first mention in each message, including in relayed subagent reports, list items, and labels; get the short form and the gloss with `records.py names`.

The catalogue of passes, their lenses, and how to suggest them for a piece is
`passes.md` next to this file. The log is managed only
through `${CLAUDE_PLUGIN_ROOT}/scripts/passes.py` (below, `passes.py`), which
reads it strictly and refuses unsafe steps; when it refuses, say why in one line
and ask, never edit the log around it. A lens's author-side text, its Pass
mode text (the `Pass` lines of its concerns), is printed by
`${CLAUDE_PLUGIN_ROOT}/scripts/lens-mode.py <lens>`; never read the agent
files themselves, which are reviewer prompts.

A pass covers one worktree. If this conversation was compacted mid-pass, re-read
this file before going on.

## Suggesting passes

"What passes does this need": find the piece (a brief record the user names or
the conversation is about, else the paths the user names, else the branch's
changes), and suggest passes as `passes.md` describes. Show the list with one
reason each, in a few lines. Do not start one.

## Running a pass

Inside a milestone (the `building` skill's Milestones), the happy-path pass
is the draft: start it, then build it in handoffs as that skill describes
(logged in the build log) instead of listing items, and end it when
the draft is whole. The other passes run as below, one after another, and stop
where the last paragraphs of Milestones in the `building` skill say a milestone
stops for the branch's role.

The request to run a pass is the go-ahead to edit and commit for it, under the
commit rules below.

1. **Start.** Resolve the focus to a catalogue pass and its lenses, keeping only
   those whose categories the piece touches. Run `passes.py start <worktree>
   <focus> --lenses <a,b> --mode <claude|guide> [--piece <brief>]`. When it refuses
   for uncommitted tracked files, show them and ask whether to commit them
   first or leave them out (`--leave-out`); when another pass is open, ask
   whether to end or abandon it.
2. **List the work.** Print each lens's Pass mode text, read the piece's brief
   (if any) and the code the piece touches, and write what this pass will do in
   this code as items: `passes.py item <worktree> <pass> "<what, with
   path:line>"`, one per change, specific enough that someone else could do it.
   Leave out anything another pass in the catalogue owns, and an edge case the
   code already tolerates: it is raised, not listed, as the `writing-code`
   skill's section "Edge cases the code already tolerates" says, and is
   recorded as step 8 of "After each handoff" in the `building` skill records
   an `edge cases raised:` entry, with `--from <the pass>`. An item that adds
   a defense carries the reason a rerun of the step cannot be made to
   converge, or the effect a rerun would repeat, as the `writing-code` skill's
   section "Rerun first" says; otherwise the item is to make the rerun
   converge. Show the items in a few lines.
3. **Write.** Follow the `writing-code` skill for the code and the `building`
   skill for the handoffs throughout.
   - Claude mode: do the items, one coherent change per commit: group items
     that change the same code into one handoff, and hand each to Intake in
     the `building` skill, its first line `Source: pass`, with the `building`
     skill's Pass entry from By kind pasted word for word, the lens's Pass
     mode text, and the items as its goal, and the pass's model hint (a
     pass's items are usually sonnet, medium; prep refactors that reshape
     shared code, opus, high). Intake says one line per handoff, sends it,
     reads the report as "After each handoff" there describes, and commits.
     Items of a few lines are done inline, as Intake's inline route. Mark
     each item as it lands (`passes.py done <worktree> <pass> <k>`, or
     `--na "<why>"` when it turns out not to apply). Stay inside the items: something outside them goes in a
     line to the user, not into this pass. An item the pass cannot finish is
     deferred as "Items" in `skills/review/tracking.md` describes, with the
     pass item as the source (`<pass>.<k>`).
   - Guide mode: stop after the list. The engineer writes and commits; when
     they say they are done, mark the items they name and go on.
4. **End.** `passes.py end <worktree> <pass>`. It refuses while tracked changes
   are uncommitted; it reports items not done and whether the pass made no
   commits (then there is nothing to check; say so and stop).
5. **Check.** The pass review. Get the range with `passes.py range <worktree> <pass>` (it refuses
   when the pass was rebased; offer to abandon it or re-anchor by hand). Then
   run the review headless, so its orchestration stays out of this session:

   ```
   claude -p "/clerk-dev:review <start>..<end> --standalone --pass <pass> --lenses <lenses> --no-pr-comments"
     --allowedTools "Bash(git blame *)" "Bash(git check-ignore *)" "Bash(git diff *)"
     "Bash(git log *)" "Bash(git merge-base *)" "Bash(git remote set-head origin --auto)"
     "Bash(git rev-parse *)" "Bash(git show *)" "Bash(git status *)"
     "Bash(git worktree list *)" "Bash(gh pr view *)" "Bash(gh pr diff *)"
     "Bash(gh pr list *)" "Bash(mkdir *)" Read Grep Glob Agent Write
   ```

   from the worktree, in the background, output to a log in the scratchpad.
   When it ends, take the run directory from its `RUN_DIR:` line (the run label
   is its last path segment). When the log has no such line, take the label
   from `passes.py run <worktree> <pass>`, the newest finished run that
   reviewed the pass's range; when that finds none too, show the log's last
   lines and stop without recording a check. A run from either source that has
   no `report.md` did not finish, since a review writes it last: stop the same
   way. Read only the run's
   `summary.md`, count the findings per lens from `merged.md`
   (`grep -c "lens: <lens>"`), and record the result:
   `passes.py check <worktree> <pass> --run <label> --ran <lenses that ran>
   --findings <lens>=<n>,...` (or `--result empty|error`). It exits non-zero
   when a requested lens did not run; say which. Then show the lifecycle strip (`skills/review/tracking.md`).
6. **Report** in a few lines: the commits, items done and not applicable, and
   the pass review's findings by lens with the run label. A pass outside a
   milestone then puts its open Discuss deferred items to the user as one list,
   as Milestones' Complete step in the `building` skill describes. The pass ends here.
   Inside a milestone in the author role, mark and fix the findings as
   Milestones in the `building` skill says, without waiting. Otherwise findings
   are fixed through `review-fix` with the run label ("fix F-k3f9 <label>") or
   `review-triage`, as the stops in Milestones of the `building` skill say. A pass outside a milestone names its next step as "The next step
   after committed work" in `skills/review/tracking.md` says; its own pass
   review counts only as far as status reports it. After the report, run a closing checkpoint, as "Closing checkpoint" in the `checkpoint` skill describes.

## Answers during a pass

When an item needs a choice, or a builder stops on one, weigh it with
the `deliberate` skill before asking. Put the answer in the
builder's handoff, and when it changes what the pass does, in its items
(`passes.py item`, or `passes.py done ... --na "<why>"`).

When the user's answer carries guidance (a rule beyond this case), or says
`guidance: ...`, record it as "Guidance from answers" in
`skills/review/tracking.md` describes, and say so in one line.

## Commit rules

Commits follow the Commit step of "After each handoff" in the `building`
skill. A message never names the pass or its id. Never push or amend; a
pass's range depends on its commits staying put.

## Other requests

- "Check the pass", "review the pass": steps 5 and 6 for an ended pass.
- "Abandon the pass": `passes.py abandon <worktree> <pass> --note "<why>"`. Its
  commits stay; say so.
- "List the passes", "how are the passes doing": `passes.py list` or
  `passes.py stats`, shown as they are. `stats` counts findings per lens across
  checked passes and the plugin version each used, the signal for whether a
  lens's Pass mode text works.
