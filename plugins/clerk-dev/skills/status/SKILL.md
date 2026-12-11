---
name: status
description: Say where a worktree's work stands and what to do next, for its review and for the feature it belongs to. Use when the user asks "where are we at", "where are we", "where are we on the design", "are we ready to build", "where are we on <an area or piece>", "where are we on the implementation", "how far along is the build", "what's built", "what's the status", "what's left", "what's next", "status of the review", "status of the feature", "anything new", "what's blocking us", "what's blocked", "anything blocking", or similar about this branch's review, fixes, follow-ups, passes, or feature records. Reports implementation progress per brief (requirements done, partial, in progress, not started; handoffs stopped on a question), new follow-ups (they arrive from other repositories at any time), passes in progress and their checks, open design questions, open items in briefs, passes in other repositories, the repository's backlog (orphaned items, cleanups whose code is gone, follow-ups this branch could take up), commits no review has read, staged changes, unmarked findings, the fix, discussion, and post queues, and findings whose code moved, then the next steps.
allowed-tools:
  - Bash(python3 *)
  - Bash(git diff *)
  - Bash(git log *)
  - Bash(git rev-parse *)
  - Bash(git status *)
  - Read
---

# Where the work stands

When talking to the user, follow "Talking to the user" in `skills/review/tracking.md`: the feature first, the bookkeeping last or not at all, a choice opening with its situation and a worked example, and ids named: every id (DEC-x7qa, BUILD-9bz3, BL-k3f9, PASS-7qm2, F-k3f9) is said in its short form with a gloss of what it is on its first mention in each message, including in relayed subagent reports, list items, and labels; get the short form and the gloss with `records.py names`.

If this conversation was compacted, re-read this file before going on: a
compacted skill may be cut short, and the steps it drops are the ones that
keep the work safe. Prefer `/clear` at a natural boundary to compaction; the
`checkpoint` skill writes down what is pending first.

Start with `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/status.py <worktree> --setup`,
which prints what the worktree is missing for feature work (a Purpose, a hub
and feature, a review workspace, a plan with done lines) or "Setup: complete."
On the repository's main branch it asks for no Purpose, because main is not a
feature branch.
Settle any gap with the user before going on: say what is missing and what it
would take to fix, and fix it when they agree.

Then run, from the worktree:

```
python3 ${CLAUDE_PLUGIN_ROOT}/scripts/status.py <worktree> [--focus implementation|design|blockers|review]
```

Pick the focus from the question. About the building ("where are we on the
implementation", "how far along is the build", "what's built", "what's left to
build", "what's the next piece", "what's the next handoff"): `--focus
implementation`, which shows only progress per brief, unlogged commits, passes,
the questions and open items of the briefs being built, and building steps.
About the design ("where are we on the design", "are we ready to build",
"what's unsettled", "what briefs are missing", "what specs are missing"):
`--focus design`. About one area or piece ("where are we on the harness", "on
bisection", "on BRIEF-4tn8"): `--area <area>` or `--area <brief>`, with the
area name as the records use it (the script lists them when the name is
not one). About the review only ("status of the review", "what's left in the
review"): `--focus review`. About what blocks the work ("what's blocking us",
"anything blocked", "what do I need to unblock"): `--focus blockers`, which
lists only handoffs stopped on a question, settle-first design questions,
follow-ups owed here, and findings to fix before merging. Anything broader
("where are we", "what's next"): no focus, which shows everything.

Its output already glosses each id on its first mention (`records.py gloss`);
keep those glosses when you show or summarize it, and gloss any id you add.

It reads only files and git: the latest review run, this repository's
backlog (its follow-ups and items, through `backlog.py`) and the hub
repository's for the feature's parked ideas, the deferred items, and the passes and the build log here and in the other
worktrees of the workspace file, the feature records and design checks in the
hub, and the commits since the review. It starts no agent and changes nothing except its record of what it showed,
which keeps one `<store name> <time>` line per backlog store it read, the time it
showed the follow-ups owed here from that store, so the next status can mark items made after it as new. Pass `--run <label>` when the user names a run.

Show its output as it is, starting with its first line, the feature's
lifecycle strip, and then the map of where the work sits
(`skills/review/tracking.md`) when it prints one. Then add one or two sentences: which step to take
first and why, when the order is not obvious from the list. The order the script
gives follows the dependencies (a handoff stopped on a question or not landed
first, then a pass in progress, then settle-first
design questions, then follow-ups and the cross-check before fixes,
since both can change what a fix should be; reviewing new commits before
marking, since a review adds findings to mark), so usually just confirm the
first step. Follow-ups owed here and the cleanups owed here (open cleanups
scoped to this branch, printed as **Cleanups owed here**) are steps with or
without a review run.

While the branch's own work has not started (no build log entry, no pass log
entry, no review run, and either follow-ups or cleanups owed here or no commits
past main), the order differs: Next opens with the most specific start (an open
brainstorm, a settle-first design question, a brief no build log names, the
follow-ups and cleanups owed here, else the worktrees the building happens in,
else the Purpose), suggests no review, and puts the Backlog
block's steps last, each beginning "Optional: ". Confirm that first step, and do
not suggest a review. On the repository's main branch there is no Purpose to
start, so status prints no Purpose line, and Next opens with picking a backlog
item and spinning up a worktree for it ("spin up BL-k3f9" or "take up BL-k3f9",
through the `spin-up` skill), before the optional chores. Its example is an
item free to take (new work, scoped to main, or orphaned), never one a live
branch owns, and the step names none when no item is free. Mention anything striking the list does not say, such as many staged
and unstaged files at once, or a follow-up whose source no longer exists.

Do not start any of the steps; the user picks one. Do not read the report, the
findings, or the diffs to embellish the summary.

The one exception is the **Backlog** block at the end of the repository part,
present when this repository's backlog has open items. It shows the open count
by kind and the oldest three items, every orphan (a feature-scoped item whose
branch is gone: "from feat/x, branch gone"), the owed cleanups whose code is
gone from the remote main with the time of the last fetch, and each follow-up,
new work or orphaned, that this branch could take up (none on the main branch,
where work is taken up by spinning up a worktree instead). On the main
branch the block instead lists every open item, for the user to pick from, as
one table per kind (ideas, follow-ups, cleanups, a kind with no items left out)
with the columns Item, What it is (the full title), Scope (new work, a branch,
"from feat/x, branch gone", or "none"), and Age ("unknown" when the item has no
date); the cleanups table adds a Status
column ("likely done" first, "still on main", "not landed yet", "waiting on
<trigger>", "not checkable", or "not checked" when the check failed), so the
gone cleanups are not listed again, and only the last fetch stays. Its steps are offers, and while the branch's own work has not started they come
last in Next, each beginning "Optional: ":
after showing the output, ask in one line per offer, each item glossed, and on
the user's yes act through `${CLAUDE_PLUGIN_ROOT}/scripts/backlog.py`:

- an orphan: `backlog.py rescope <worktree> BL-k3f9 new`, or `backlog.py set
  <worktree> BL-k3f9 dropped --ref "<why>"`, asking the user why;
- a gone cleanup: `backlog.py set <worktree> BL-k3f9 done --ref <sha>`, with the
  remote main's commit the check read (`git rev-parse --short origin/<main>`);
- a follow-up to take up: `backlog.py rescope <worktree> BL-k3f9 <this branch>`.

Say in one line what changed. What the user declines stays as it is.
