---
name: building
description: The one intake for every item that becomes code: a coding request, a brief's requirements, a pass item, a review finding, or a follow-up. Sizes each against this repository's code in the session that owns the branch, hands the work to clerk-dev:builder at a model and effort, reviews the result, commits, keeps the build log, and works milestones. Use when the user says "build the plan", "build the next step", "build BRIEF-4tn8", "build F-k3f9", "start building", "send the next handoff", "run the subsumption review", or similar; and, in a worktree with a .clerk-dev/ directory, before any edit for a request to change code however it is phrased: "do a to d", "make that change", "fix it", "go ahead", "implement that", or a yes to changes the session itself proposed. The builder agent does not load this skill; it preloads writing-code.
allowed-tools:
  - Bash(git add *)
  - Bash(git diff *)
  - Bash(git grep *)
  - Bash(git log *)
  - Bash(git rev-parse *)
  - Bash(git show *)
  - Bash(git status *)
  - Bash(python3 *)
  - Read
  - Grep
  - Glob
  - Agent
  - Write
---

# Building

When talking to the user, follow "Talking to the user" in `skills/review/tracking.md`: the feature first, the bookkeeping last or not at all, a choice opening with its situation and a worked example, and ids named: every id (DEC-x7qa, BUILD-9bz3, BL-k3f9, PASS-7qm2, F-k3f9) is said in its short form with a gloss of what it is on its first mention in each message, including in relayed subagent reports, list items, and labels; get the short form and the gloss with `records.py names`.

If this conversation was compacted, re-read this file before going on: a
compacted skill may be cut short, and the steps it drops are the ones that
keep the work safe. Prefer `/clear` at a natural boundary to compaction; the
`checkpoint` skill writes down what is pending first.

The feature records exist so that design choices are settled outside the code.
Once they are, building is handed off: the session that owns the branch keeps
the judgment (what to build, in what order, whether the result is right) and
the commits, and hands each part of a piece to a `clerk-dev:builder` agent
in a handoff. This keeps the session's context for the whole feature instead of
filling it with one file's details, and gives every handoff a check before it
lands.

## Before the first handoff

Before handing off or writing the first code on a branch, run
`${CLAUDE_PLUGIN_ROOT}/scripts/status.py <worktree> --setup` and settle each
gap it prints with the user before building. When a session resumes building,
show the map of where the work sits (`skills/review/tracking.md`) before the
first handoff. Three of its gaps are this skill's own:

- No Purpose in `.clerk-dev/branch-notes.md`: draft it as
  `skills/review/tracking.md` describes and say in one line where.
- No Role line there: infer it as Branch notes in `skills/review/tracking.md`
  describes, and say it in one line.
- The work is not cut into milestones: the feature's active plan names, for
  each step, its pieces, its brief, and what is done when it ends. If there is
  no plan, or its steps have no done line, propose the milestones to the user
  (a short numbered list) and record them as a plan, or a new plan superseding
  the old one, with the `feature` skill. Small changes with no feature records
  skip this.

The others (a hub and feature, a review workspace, workspace rows whose
worktree is missing) are settled as the output says.

The setup check prints no gap for a Role line that says `reviewer`, so read the
role with `records.py role <worktree>` as well. When it is `reviewer`, whether
just inferred or already marked, say in one line that the branch is marked
reviewer and ask once whether the role is now author, since a request to build
on a reviewed branch most often means the inference was wrong; on yes, run
`records.py role <worktree> --set author`. A headless session does not ask.

## Intake

Every item that becomes code enters here, after the setup check: a coding
request, a brief's requirements, a pass item, a review finding, or a
follow-up. Intake sizes the item, applies the scope test, and says one line
for it before anything is handed off.

### Size and route

Size the item against the code of the repository it is in, in the session
that owns that branch, never in the repository that sent it: only that code
shows how far the change goes. Most items size in one line, as the
`deliberate` skill's trivial exit does.
An item that changes a widely used type or shape, one that code outside the
module declaring it reads or builds, is the exception: size it by running the
repository's type check or compile, or its test run where it has neither, on a
scratch edit and counting what breaks, not by an estimate or a grep for the
field's readers, because code that drops or rebuilds a value without naming the
field never shows in a grep. Count the distinct source files the errors name
(for a test run, the failing test modules) with a command, and keep only the
count and a short sample in context. Reverse the scratch edit by hand before the item is
routed, editing back only the lines it changed, never with a git command that
resets a file, such as restore, checkout, or stash, because those also drop
uncommitted work in the same file.

An item that is already `in-progress` with an active brief as its reference
(a finding's reference in `status.tsv`, a follow-up's Outcome) is being built
as that brief: it is not sized again. Say so in its intake line and go on, in
a queue to the next item.

- Small, one handoff and one commit: send one handoff, as "The handoff"
  describes, or do it in the session when the handoff would be longer than
  the change (What stays in the session).
- Large, many files, a shape others build on, or a new state to handle:
  grow it into a piece, a brief plus a one-step milestone, as "Growing an
  item" describes, without asking: the intake line, with a sentence on what
  the change reaches (the count of files that break, for a scratch edit),
  tells the user. Never cut the item into handoffs
  without a brief. When the user says not to grow it, the item stays open at
  its source with the route they chose as its note. An item the run offered
  itself (a builder's offered refactor, or a finding the session marked Fix
  after a pass review) is proposed to the user instead of grown, because a
  milestone the run grows for itself can offer the next one, and nothing
  else would stop the chain.
- Unclear: weigh it with the `deliberate` skill, the local code as its
  facts; its answer routes the item as small or large.

Items reach intake in these ways:

- a request from the user, in any words: a yes to changes the session
  proposed, or picks from a list it gave ("do a to d"), is a request for each
  picked item, sized together as a queue;
- a pull request review comment the user wants addressed: when the branch has
  a finished review run, bring the comments in with the `review` skill's
  `--pr-comments-only` and fix them as findings through `review-fix`;
  without a run, each comment is a request;
- a brief's requirements, from Milestones;
- a pass item, from the `pass` skill;
- a finding, from the `review-fix` skill ("fix F-k3f9", and the triage
  queue through its Queue mode), bringing its handoff block and how it
  closes; or handed to this skill directly ("build F-k3f9"): its handoff is
  `Source: finding` with the Finding entry of By kind pasted, pointed at the
  run files as the `review-fix` skill's Build the handoff step lists them;
- a follow-up, from the `followups` skill (one item or its work list),
  bringing its handoff block and how it closes; or handed to this skill
  directly ("build BL-k3f9"): its handoff is `Source: follow-up` with the
  Follow-up entry of By kind pasted, filled from the item as the `followups`
  skill's Build the handoff step lists;
- several of these handed over together, a queue, sorted as "Queues"
  describes.

### Growing an item

Growing turns a large request, finding, or follow-up into a piece: a brief
and a one-step milestone, with no pieces record. Only size grows an item:
intake sized it large, or a builder reported `size: too big` on a small
finding, follow-up, or request (After each handoff, step 4). `scope: out`
never grows an item; it takes the source's row of the Scope table, whatever
the item's size. Grow it without asking:

1. Write the brief: `records.py new <hub> brief "<title>" --from <the item>
   --area <area>`, where the item is `<item>` for a follow-up, `<finding>` for a
   finding, or "this session" for a request, and the area is chosen as the
   `feature` skill's Areas section says. Draft it as that skill's brief step
   in "Writing each type" describes, giving the drafting subagent, in place of
   a pieces row, the item's By kind entry with the material its handoff would
   point at (the run files for a finding; the item and `git -C <path> show
   <sha>` for a follow-up; the user's words for a request) and the sentence
   on what the change reaches. Items that share files and size large
   together grow into one brief, its `--from` naming each. The brief is
   active at once.
2. Give it a one-step milestone. When the feature has an active plan, write a
   new plan that supersedes it, restated in full as "Replanning writes a new
   plan" in the `feature` skill's `records.md` says, with the piece appended
   as a step naming the piece, "brief <brief>", and a done line in the
   item's words, and edit the Plan line of every milestone under way to the
   new plan's step, as Milestones step 1 says. Plan the milestone itself only
   when its work begins, because `build.py milestone` records the commit the
   milestone starts at, and one recorded while another milestone is under way
   would count that milestone's later commits as this one's. Then run
   `build.py milestone <worktree> --step <plan step> --passes <list>`, or,
   when the feature has no plan, `build.py milestone <worktree> --brief
   <brief> --piece "<title>" --passes <list>` and write no plan. The pass list
   is the one Milestones step 1 gives. Until then the grown item waits:
   `status --focus implementation` lists its brief with none of its
   requirements logged as built, and with a plan the map shows its step not
   started.
3. Mark the source item `in-progress`, naming the brief: a finding with
   `render-report.py --set <finding>=in-progress:<brief>`, re-rendered as the
   `review-fix` skill does, its instruction unchanged; a follow-up with
   `backlog.py set <worktree> <item> in-progress --ref <brief>`. A request has nothing to mark; the brief's Goal quotes it.
   Items grown into one brief are each marked alike.
4. Say its intake line, routed `grown into <brief>` with when its milestone
   runs: after the milestone under way, since passes cannot nest, unless the
   user says now; then end or abandon the open pass first, as the `pass`
   skill's Start step asks.

The piece is built like any other: its handoffs are `Source: piece`, logged
with `build.py add` and `done`, and its source items close when it is built
(After each handoff, step 7).

### Scope

Apply one scope test to every item: the Branch scope rule in the guidance
file that `guidance.py` writes (The handoff, item 3), read there
rather than restated here. The item's source says what the branch owes:

| Source | What the branch owes | Reaching deployed code Purpose does not cover |
| --- | --- | --- |
| Finding | What Purpose covers; nobody asked for the change | Propose the fix and its rollout considerations, and change no code |
| Follow-up | The work, whatever its size | Ask the user once, add a dated line to Purpose under "Deployed code it changes on purpose", and go on |
| Request | What the user asked | As a follow-up: ask once, add the dated Purpose line, and build |
| Brief requirement or pass item | The work, in scope by its record | As a follow-up: ask once, add the dated Purpose line, and go on |

Size and scope are separate answers: too big for one handoff routes to a
piece, and not this branch's business routes to a proposal, so a large
follow-up is still owed. A builder's `size: too big` and `scope: out` come
back to these routes, as steps 3 and 4 of "After each handoff" describe.

### The intake line

Say one line per item before its handoff is sent, giving its size, its route,
and its scope answer:

```
<item>: <small | large | unclear>, <route>; scope: <in | out, proposed | out, asked once>
```

The route is one of `one handoff`, `inline`, `to
deliberate`, or `grown into <brief> (<milestone>, runs after <milestone> | now)`;
in a queue, a grown item's line ends `; leaves the queue`. An item already
being built is not sized, and its line is `<item>: being built as
<brief>`.

The line is not written to any file: the build log entry, when the route
builds a record, and the source item's note, when it does not, carry what
persists.

### Queues

A queue is several items handed to intake together ("build BL-m2xq, BL-k3f9, BL-p9ws",
"build F-4tn8, F-9bz3, F-m2xq"). Sort it in one pass before any handoff, as "Sort in
one pass" under "Several items waiting" in the `deliberate` skill sorts
choices:

1. Gather the files each item reaches, once, and size the items that share
   files together; a group that shares files and sizes large grows into one
   brief.
2. Say one intake line per item.
3. Grow the large ones as "Growing an item" describes, each leaving the
   queue with its line and its sentence on what the change reaches.
4. Run the small ones, one handoff and one commit each, in the queue's order,
   with no question. Before each item, check that the tree is clean:
   `git status --short --untracked-files=no` prints nothing. When it prints
   anything, stop the queue and show those files, since no item owns them.

Nothing in a queue asks. A stop that would need the user
(a builder's `scope: out` or `size: too big`, failed tests, a question, or a
guidance rule that cannot hold) is recorded on the item as its source's skill
records a stop in a queue, with its edits reverted as Leftover edits says for
a queue, and the queue goes on.

## What stays in the session

- Settling choices. When a handoff needs a choice no record settles and it
  shapes code others build on, settle it with the user first (the
  `deliberate` skill) and record it (a decision, or an open item resolved in
  the brief), then hand it off. An agent that stops on a `questions:` line is
  handled the same way.
- Cutting each piece's work into handoffs and ordering them.
- Reviewing each result, running its tests, and committing it.
- Changes small enough that the handoff would be longer than the change: a few
  lines, one obvious edit. Do those inline.

## Handoffs

A handoff is one requirement or a few that belong together, or one port of
reference code, with tests that prove it, small enough to review in a few
minutes: usually a module, an entity with its migration, a set of DTOs, an
executor step. Cut along the brief's requirements, and order handoffs so each
builds on committed ones.

## Model and effort

Pass `model` and `effort` on each builder call:

| Handoff | Model | Effort |
| --- | --- | --- |
| Foundation work, where a mistake is expensive to undo: the feature's central types and extension-point interfaces that every later handoff builds on; schema changes to tables that are already deployed; concurrency or state-machine code with no settled pattern to follow | fable | high |
| Other shape-setting code others build on: types, interfaces, cross-module wiring, new schema and migration design, concurrency-sensitive code | opus | high |
| Implementing to a settled brief inside established patterns; ports of reference code; their tests | sonnet | medium |
| Mechanical edits: moves and renames with their import updates, regenerated files, applying one pattern across files | sonnet | low |

Fable is for the few handoffs in the first row, not a default: it costs about
more than Opus per token (the plan-sizing weights in the `review` skill
say how much), from the same usage pool. Most features have a handful of such handoffs, near
the start.

Raise a handoff a row when its first attempt comes back with deviations or
failing tests that point at reasoning, not at the handoff; a handoff that fails
that way at Opus goes to Fable.

Not every account has Fable, and its rate limits can be reached while
Opus still has room. When a
builder on Fable fails because the model is unavailable or a limit is
reached, run the same handoff on Opus at the same effort, say so once in a line,
and use Opus for the rest of the session's Fable handoffs, as Model fallback in
the review skill describes.

## The handoff

Give paths, not contents, for code and records. Every handoff gives:

1. `Source: <piece | pass | finding | follow-up | request>` as its first
   line, and `Reference: <path or git ref>` when porting.
2. The goal in a sentence or two.
3. The decisions to follow, by id and path, and the guidance file's path:
   `guidance.py <worktree> --for <the piece's brief> --out
   <scratchpad>/guidance-<area>.md` writes the guidance file (Branch notes in
   `skills/review/tracking.md`; `--area <area>` names the area directly).
4. The files expected to change, and any it must not touch.
5. The tests to write or port, and the exact command to run them.
6. The user's rules that bear on code, restated: the user's instructions
   beyond the repository's conventions (for example a no-comments rule). Do
   not assume the agent sees the user's own instructions; restate the ones
   that apply.
7. Model and effort, on the invocation, from Model and effort above.

After the `Source:` line, paste its source's entry from By kind below word for
word as its own block, and the Reference entry too when porting. These are
instructions, not code or records, so they go in whole. A piece's handoff is
`Source: piece`; a change the user asked for with no brief behind it is
`Source: request`.

### By kind

What each handoff adds, pasted word for word:

1. Piece: the requirements by brief id and number with the brief's path,
   and the later handoffs and pieces that touch the same code.
2. Pass: the one lens's Pass mode text (`scripts/lens-mode.py <lens>`) and
   the items as the goal; stay inside the items.
3. Finding: the run files to read (the merged entry's claim, scenario,
   steps, evidence, fix, and snippet; the verifier's note; the notes file;
   the guidance file), the review context sections for the finding's lens,
   a pull request comment and its replies when they stand in for claim and
   scenario, the text of a linked comment, and the user's own words quoted,
   which override the recommendation; read the code the evidence names at
   its current state, since line numbers may be off and function names are
   reliable; make the smallest change that makes the scenario impossible,
   covering the sibling paths the evidence names, and when the scenario is a
   failure of a rerun-safe step, follow rerun first in the `writing-code`
   skill: make the rerun converge rather than add a defense; add or update a test that
   reproduces the scenario and passes with the fix.
4. Follow-up: the item's text is the need and its `Contract:` the contract,
   changed (old to new) or wanted (the shape another repository needs, and how
   it differs from today's); read the source change with
   `git -C <path> show <sha>` and check both against it; the item does not
   say how to change this repository, so shape the change from the local
   code, and for a wanted contract this repository is the provider and builds
   the shape asked for; an older item whose text prescribes a change is the
   sender's guess, and the contract wins; when the handoff gives the
   `stale-findings.py <run> --open-in <files>` command, list those findings
   before editing and treat them as context, not work; where one's
   recommendation conflicts with the contract, the contract wins and
   `findings:` says so.
5. Request: the user's words as the goal, and the files it reaches.
6. Reference (with any source): the reference by path or
   `git show <ref>:<path>`; keep its behavior and tests, changing only what
   the new structure, the decisions, or this repository's patterns require;
   a test weakened or dropped to make the port pass is a deviation.

## Order and parallelism

Run handoffs one at a time by default. Run two at once only when they change
disjoint files and their tests share no resources (databases, ports, fixtures);
many repositories' integration tests share databases and must never run
concurrently. A larger fan-out is a multi-agent workflow, which runs only when
the user asks for one.

## The build log

The build log is kept with
`${CLAUDE_PLUGIN_ROOT}/scripts/build.py` (below, `build.py`). An entry is
written only for a route that builds a record: a brief's requirements, a
piece grown from an item included, through `build.py add` and `done`; or a
decision, plan step, or whole brief, through `build.py built`. A small
finding, follow-up, or request gets no entry: it closes at its source with
its commit, as its source's skill closes one, and status already reports
that commit as a branch commit no entry names. Status reports a brief's
progress from the log, so a brief's handoff not logged is invisible there:

- when handing off: `build.py add <worktree> "<title>" --brief BRIEF-4tn8 --reqs 4,5
  --decisions <the decisions item 3 of The handoff cites, as DEC-x7qa,DEC-m2k8>
  --model <model> --effort <effort>`, which prints the handoff's id (`api:feat/x:BUILD-9bz3e1w`);
- when the agent stops on a question: `build.py stop <worktree> BUILD-9bz3 --question
  "<the question>"`; after it is settled and recorded, `build.py resend` with
  the new model or effort if they changed, and with `--decisions` giving the
  whole list, the earlier ones and any decision the answer recorded, since
  `--decisions` replaces the list;
- when it is sent back with a correction: `build.py resend <worktree> BUILD-9bz3
  --note "<what changed>"`;
- after committing: `build.py done <worktree> BUILD-9bz3 --commit <sha> --covered
  "<the report's requirements line, as 4:done,5:partial: what is missing>"`,
  adding `--deviation "..."` for each one accepted;
- when dropped: `build.py abandon <worktree> BUILD-9bz3 --note "<why>"`;
- after committing work that builds a decision, a plan step, or a whole brief
  rather than requirements: `build.py built <worktree> DEC-x7qa --commit <sha>`
  (`PLAN-k3f9.4` for a plan step). Any skill that commits does this when its handoff
  names a record the commit builds, and never cites the record in the commit
  message. A rebase that changes the hash is followed by its `Subject:` line;
  `build.py relink <worktree>` persists the re-found commits and lists entries
  it could not follow, and `build.py relink <worktree> BUILD-m2xq --commit <sha>`
  re-links one by hand. `build.py records <worktree>` lists the records logged
  as built.

When a decision takes a requirement out of a brief (moved to another brief,
or no longer wanted), do not supersede the brief to delete one line: run
`build.py drop <worktree> --brief BRIEF-4tn8 --reqs 17 --why "<the decision that
dropped it, and where it went>"`. The requirement leaves the brief's count and
shows as dropped in the checklist; the brief itself stays as written.

A change done inline gets an entry only when it covers brief requirements:
a handoff added and marked done in one go, so the brief's progress stays
whole.

"Log the built work" (status suggests it when the branch has commits the log
does not name): list the branch's commits since its base, read each one's
message and the files it changed (`git show --stat`, and the diff only where
the message does not say), match it to the brief's requirements or to the
decision or plan step it built, and log each group of commits that make one
handoff as a handoff added and marked done, with the last commit and the
requirements it covers, partial where the commit leaves part of a requirement
for later; a commit that built a record goes in with `built`. Show the mapping in a few lines
before writing it. Commits that cover no requirement (merges, unrelated
fixes) are left out, and say so in one line. Requirement
status lives only here; the brief is not edited for it.

## After each handoff

When the report of a brief's first handoff (none logged for it before) is read, show the lifecycle strip (`skills/review/tracking.md`).

1. **Read the report.** Read it by its `status`, `size`, `scope`, `files:`,
   `requirements:`, `questions:`, `deviations:`, `edge cases raised:`,
   `refactor:`, `rollout:`, `cleanups:`, `follow-ups:`, and `contract:` lines. A report that is empty, misses a line of the
   builder's report, or has them out of order is sent back once, to the same
   builder with SendMessage, asking for the report alone; a second such report
   is handled as `status: stopped` with that as its reason, and its `files:`
   are taken from `git status --short`. In the author role (Branch notes in
   `skills/review/tracking.md`), a `refactor:` entry that is an offered
   refactor goes to Intake as a request once this handoff is committed (step
   7), after the rest of a queue, and is made as its own commit; Branch scope
   applies to it as to any request, so one in deployed code Purpose does not
   cover is proposed, not made. The `refactor:` line of a handoff that was
   itself an offered refactor is said in one line and not made, so a chain of
   refactors ends after one step. In the reviewer role it is said in one line and
   not made.
2. **Questions.** `questions:`, and a `status: stopped` that steps 3 and 4 do
   not cover, go back to the user (or are settled from the records and
   guidance) before anything else. Before asking,
   weigh each question with the `deliberate` skill, with the handoff and the code and
   records it touches as its facts, and put its decision summary to the user
   rather than the bare question. When the
   user's answer carries guidance (a rule beyond this case), or says
   `guidance: ...`, record it as "Guidance from answers" in
   `skills/review/tracking.md` describes, and say so in one line. For a
   question, or a guidance rule that cannot hold, re-send the handoff with
   the answer in it.
3. On `scope: out`, act on the source's row of the table in Intake's Scope:
   for a finding, propose the fix and change nothing; for any other source,
   ask the user once, and on yes add the dated Purpose line, write the
   guidance file again, and re-send the handoff.
4. On `size: too big`, act by source. For a piece or pass handoff, cut the
   handoff smaller and re-send it (`build.py resend` with a note on the cut),
   telling the user in one line; stop it (`build.py stop`) and weigh the cut
   with the `deliberate` skill when the cut needs a choice the brief did
   not make, or when a handoff already cut once comes back too big again. For a finding, follow-up, or request, the report means the item
   is large and intake sized it small: take Intake's large route and grow it
   into a piece.
5. `deviations:` are judged against the brief, decisions, and guidance, and either accepted (say so to the user in
   a line, and record it when it changes a decision) or sent back with a
   correction.
6. Read the diff (`git diff --stat`, then the parts that carry the handoff's
   shape), and run the handoff's tests yourself; when the builder's `tests:`
   line left the whole suite to the session, run only the modules it ran,
   since the whole suite runs once when the milestone's draft is whole and
   before a merge. Read each test file the
   handoff added or rewrote against Tests in the `writing-code` skill. Send a
   miss back once, to the same builder with SendMessage, with the correction,
   as step 5 sends a deviation back. Check the diff for a rename the handoff did not
   ask for (an existing name changed with no change in meaning) and send it
   back the same way, with the correction to restore the name.
7. **Commit.** `git add` only the handoff's files (the report's `files:`),
   never anything under `.clerk-dev/` or an untracked file the handoff did
   not create, then commit with `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/commit.py
   <worktree> <files>` and the message on stdin, never plain `git commit`. The message stands alone, because review runs,
   the backlog, and the records are local and never committed: no
   finding ids, run labels, follow-up ids, record ids, `.clerk-dev/`
   paths, or mention of the review. The subject is `<type>(<area>): <what the
   change does>`, its type as `skills/review/commits.md` says (`fix` for
   behavior the base already has, `feat` for code added on this branch). The body, two or three sentences starting from the
   builder's `summary` and written for a reader of `git log` who has never
   seen the source, says what was wrong and what can go wrong because of it,
   or for a follow-up what changed on the other side (the contract, in plain
   words), and what the change does, with the `rollout:` text when it is not
   "none". The script refuses a subject that is not in that form and
   adds the trailer `Assisted-by: Matthias' clerk-dev <version>` before the session's own
   attribution lines, so write only those, as `skills/review/commits.md` says. No push, no amend. Several items get one commit each, in the
   queue's order. When the route builds a record, mark the handoff done in
   the build log (or log the record it builds with `built`, as "The build
   log" describes), with
   the `requirements:` ids turned to bare numbers for `--covered`
   (`:feat/x:BRIEF-4tn8v2c.7: done` becomes `7:done`), and `--covered` passed only when
   the line names a brief; and
   tick the brief's open items it closes. A small finding, follow-up, or
   request gets no entry and closes at its source with the commit. When the
   commit builds a grown piece, leaving every requirement of its brief done
   or dropped (`build.py checklist <worktree> --brief <brief>` all ticked),
   close its source items, naming the brief: a finding with
   `render-report.py --set "<finding>=fixed:<sha> (<brief>)"`, and
   `<run>/resolution/<merged id>.md` written as the `review-fix` skill's
   Resolution step describes, its first paragraph naming the brief and saying that the milestone's pass review and the next
   triage's moved-code check stand in for a recheck, so no recheck runs; a
   follow-up with `backlog.py set <worktree> <item> done --ref "<sha>
   (<brief>)"`. A request has nothing to close.
8. File each `follow-ups:` line with `backlog.py add --kind followup` in the
   owing repository's backlog, as Follow-ups in `skills/review/tracking.md`
   describes, with the commit as `--origin "<this repo> <sha>"`. When `contract:` is not "none",
   check every related worktree as "Clients of a changed contract" below
   describes. Offer each `cleanups:` line as Cleanups in
   `skills/review/tracking.md` describes, with `--from <handoff>` when the
   handoff is logged, otherwise the source item. In a queue, collect the offers
   and make them once when the queue ends, so no handoff waits on an answer.
   Record each `edge cases raised:` entry without asking, as a deferred item
   (`deferred.py add <worktree> "<the case>" --from <handoff, else the source
   item> --path "left unhandled, as its siblings leave it" --open "<its
   handling>" --instruction Discuss --note "<its consensus>"`), so no handoff
   waits on one. Drop an entry that a
   rule recorded since the handoff was sent now covers, or that repeats an
   open Discuss item. They are put to the user once, as The Discuss list
   describes.
9. Say one line: the handoff, the commit, the tests, anything accepted, the
   rollout considerations when `rollout:` is not "none", the edge cases step 8 recorded when there are any, the source items step 7 closed, and the count it moves
   ("BUILD-9bz3 (export dialog) done in 4c1e2ab, tests pass: BRIEF-4tn8 now 27 of 32").
   The follow-ups and cleanups step 8 filed are listed in the next summary as
   "Talking to the user" in `skills/review/tracking.md` says.
   When the last handoff of a request or a queue lands outside a milestone,
   end with the next step as "The next step after committed work" in
   `skills/review/tracking.md` says.

**Leftover edits.** A stopped report whose `files:` is not "none" left edits.
Interactively, show the files and ask whether to keep them (the source item
records them as `in-progress`, as its skill closes one) or discard them
(revert the listed files and delete those marked "(new)"). In a queue, revert
and delete them without asking, note it on the item, and go on.

Whenever you report progress against a brief at more length (the user asks,
the draft ends, a milestone's passes are done), show `build.py checklist
<worktree> --brief BRIEF-4tn8` as it prints it: one checkbox per requirement, ticked
when done, with partial and in-progress items marked. Never list requirement
numbers in prose ("1 to 18, 20 to 24 done; 19, 25 to 28 open").

### Clients of a changed contract

The builder sees only this repository, so its `follow-ups:` covers the clients
it happens to know about. When its `contract:` line is not "none", check every
related worktree yourself, without a model:

1. The worktrees: every other row of the workspace file
   (`paths.py <worktree> workspace`; `skills/review/workspace-manifest.md`). When the file is missing, check
   nothing elsewhere: say in one line that no other repositories are known for
   this branch, so their clients were not checked, and that a feature review
   sets them up.
2. Search each: `git -C <worktree> grep -l -F -e <term> -e <term> ...` with the
   terms after `search:`. Print only the count of files per worktree.
3. A worktree with hits and no follow-up yet for this change (`backlog.py list
   <that worktree> --owed --full`) gets one, through `backlog.py
   add --kind followup` in that repository's backlog as Follow-ups in
   `skills/review/tracking.md` describes, with the builder's contract sentence
   in the `changed:` form as `--contract`, this commit as `--origin "<this
   repo> <sha>"`, the finding as `--finding`
   when the item is one, and as text the need: the part after `needs:` of the
   builder's `follow-ups:` line for that repository, or, when it has none, the
   behavior the `contract:` sentence implies for a reader of the old shape.
   Name the files that matched as where the old contract is relied on, not as
   the change to make. A worktree with no hits gets nothing.

## Milestones

A builder holds one focus at a time: the draft, or one pass. The focuses
are applied by orchestrating passes, not by adding checklists to a handoff. A
handoff never quotes a lens's text, except the one lens of the pass it belongs
to.

A milestone is a numbered step of the feature's active plan: a checkpoint
where the work so far gets its review passes, not a point to merge or open a
pull request. Merging and pull requests are the user's call, never a next
step a milestone suggests. Work it as a sequence of passes, with the `pass`
skill:

1. **Plan it** when its work starts: `build.py milestone <worktree> --step
   PLAN-k3f9.2 --passes <list>`, where PLAN-k3f9.2 is step 2 of plan PLAN-k3f9. The log takes the
   brief and the piece from the step and keeps the pointer, so it does not
   restate the plan; it stops when the plan or the step is missing, or the plan
   is not active. When the step names no brief, add `--brief`; a log with no plan
   takes `--brief BRIEF-4tn8 --piece "<piece>"` instead. The list is prep, happy-path,
   then the passes `skills/pass/passes.md` suggests for the milestone's brief,
   in the order it gives; security is required when it is in the list. Show the
   plan in one line, then show the lifecycle strip (`skills/review/tracking.md`), and go on. When the plan is replaced, status flags a
   milestone under way that points at a step that is gone or a superseded plan;
   edit its Plan line in the build log to the new plan's step.
2. **Prep**, the refactor-first pass, looking ahead to the milestone's later
   handoffs and the plan's later milestones; it may end with no changes.
3. **The draft** is the happy-path pass: start it, build it in handoffs as
   above (logged in the build log, committed one by one), end it when the
   draft is whole, run the whole test suite once, and run its pass review.
4. **The other passes**, in order, each as the `pass` skill runs one: its own
   builder with its one lens's Pass mode text, then its pass review.
5. **Subsumption review**, after the last pass's review and, in the author
   role, its fixes, as Subsumption review below describes.
6. **Complete** when every planned pass has run or was skipped with a reason
   (`build.py skip <worktree> MILE-2c8v <pass> --why "..."`; never a required one),
   the required passes' findings are triaged, and, for a milestone with a
   recorded start, the subsumption review is recorded.
   Walk the Discuss list after the subsumption review's verdicts are built, as
   The Discuss list below describes.
   `build.py milestones` and
   status say where each milestone stands and what runs next; a complete
   milestone leads to the next one, and the message that starts it shows the
   map of where the work sits (`skills/review/tracking.md`). When the last milestone completes, show the lifecycle strip (`skills/review/tracking.md`). Then run a closing checkpoint, as "Closing checkpoint" in the `checkpoint` skill describes.

The role (Branch notes in `skills/review/tracking.md`) sets where the sequence
stops.

In the author role, run it to completion with no pause between steps: the
passes, their pass reviews, the fixes of their findings, the subsumption
review and its verdicts, and the next milestone. After each pass review, mark each finding Fix as recommended when it
has one recommendation, is in Branch scope, is sized up to medium, and its fix
does not start "Discuss first:"; mark every other finding but a credit Discuss
(`render-report.py --instruct <finding>=fix|discuss`). Run the fixes at once
through the `review-fix` skill's Queue mode, one commit each. The discussions
wait for the Discuss list in step 6. Stop and bring to the user: a question a
builder stopped on or the records do not settle, a Branch scope answer that
needs the user's yes, tests that still fail after the fix attempts, a guidance
rule that cannot hold, a stop the user asked for, any finding rated major or
blocker that you marked Discuss (triage it before the next pass, since later
passes build on the code; list the run's major and blocker findings with
`grep -E "^- id:|severity: (blocker|major)" <run>/merged.md`, which prints each
severity under its finding's id), any finding of a required pass's check that you marked Discuss,
and the Discuss list at the milestone's end. A whole-branch review's report stays
the user's to mark; `review-triage` suggests marks for it. Rerunning a pass needs the
user's ask in either role; the milestone's planned passes run without pausing.

In the reviewer role, and while it is `unset`, run the sequence without pausing
between passes, and stop and bring to the user: a question a builder stopped on, a check that found anything rated
major or blocker (count them with `grep -cE "severity: (blocker|major)" <run>/merged.md`), any finding in a required pass's check, or the subsumption review's inventory.
Minor findings collect in their pass's run for triage at the end. Never start
fixing a pass's findings, or rerun a pass, unasked; the user triages them.

### Subsumption review

After the last pass's review and, in the author
role, its fixes: list the defenses the milestone added and remove the ones
a later change made redundant, because no pass looks back at a defense once its own pass review
is done. Defense, rerun, and convergence test mean what the `writing-code`
skill says.
- `build.py range <worktree> MILE-2c8v` prints the milestone's commits as
  `<start>..HEAD`; write `git diff <range>` to
  `<scratchpad>/defenses-MILE-2c8v.patch` without printing it. When `range`
  refuses, a milestone with no recorded start was planned before this step
  existed and gets no review; when HEAD no longer reaches the start, ask the
  user for the range.
- Launch one `clerk-dev:lens-tech-debt` agent, as the `review-fix` skill
  launches a recheck: `DIFF` that patch, `SCOPE: all`, `SLICES: none`, the
  usual `CONTEXT`, the guidance file handoffs get as `GUIDANCE`,
  `FOCUS: defenses`, and as `KEPT` what `build.py kept <worktree>
  MILE-2c8v` prints, the defenses an earlier run of this review kept. Save
  its reply with `agent-reply.py <output_file> --out
  <scratchpad>/defenses-MILE-2c8v.md`. The inventory stays out of the
  ledger, because a second run after a cleared conversation lists only the
  defenses still there.
- Who picks the verdicts follows the role table in Branch notes
  (`skills/review/tracking.md`), and a verdict the user does not pick
  counts as kept. Each remove or simplify verdict goes to Intake as a
  request, the verdicts together as a queue (Queues), one commit each. Its handoff makes the
  verdict's `change`, removes the tests the inventory names for that
  defense, and adds a convergence test when the step has none. A handoff
  that stops, or whose convergence test does not pass, leaves the defense
  in place, and its verdict counts as kept, with that reason.
- Record each defense as soon as it counts as kept, with its reason (the
  lens's `keep` verdict, the user's choice, or the handoff that failed and
  why): `build.py keep <worktree> MILE-2c8v "<defense> at <path:line>" --why
  "<reason>"`, because a second run reads the kept list and would otherwise
  judge the defense again, resending a handoff that already failed or asking
  the user again.
- Record the result once the verdicts are built, with zeros for an empty
  inventory: `build.py subsumption <worktree> MILE-2c8v --kept <k>
  --removed <r> --simplified <s>`. Until it is recorded, status shows the milestone as waiting on this review.

Run the review also when the user asks ("run the subsumption review"): over
the milestone under way, or, when none is, over the range the user names.
Neither is recorded, its kept defenses included, because a run before the
milestone ends would let its own review skip the commits that come after it.
The one exception is a review over review fixes, the `<start>..HEAD` range
that status's "Review fixes since" step names: run it as above with that
range in place of the milestone (`build.py kept`, `keep`, and `subsumption`
take `<start>..HEAD` where they take MILE-2c8v), because `subsumption` then
records the range's end, and status measures only the fix commits after it,
so the step clears.

### The Discuss list

Walk the Discuss list after the subsumption review's verdicts are built in a milestone,
because a removed defense can take a raised edge case's code with it: put
the open Discuss deferred items the milestone raised, and in the author role the findings its
pass reviews left at Discuss, to the user as one list,
weighed as "Several items waiting" in the `deliberate` skill, each with
its consensus. Record each ruling without asking, as "Guidance from
answers" in `skills/review/tracking.md` describes, as a repository rule
with the consensus in its Why (`records.py new <worktree> guidance
"<rule>" --scope repo --from <the item>`), confirm it in one line, and
write the guidance file again; when the user narrows the ruling to the
feature or the branch, the rule goes to that scope. Close the item
`wont-fix` naming the rule when the case is left. When the ruling is to
handle the case, send the handling in this branch's code through Intake as
a request, its own commit, and close the item `fixed` with the commit.
An entry the user puts off stays a deferred item, and no rule is written.
Work outside a milestone (a queue, one request, a follow-up list) puts its
list once, when it ends.
