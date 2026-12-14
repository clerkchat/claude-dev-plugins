# Feature records

A feature's records are its history: what was considered, what was settled, and
how it was broken down and planned. They live in the hub worktree, at
`<hub>/.clerk-dev/`, and are never committed.

A feature is one unit of deployment: one worktree per repository, one pull
request each, deployed together. A work branch merged back into the feature's
branch is part of it. A later refinement is a new feature with its own
worktrees and records; features are not tracked across each other.

```
.clerk-dev/
  feature.md                  every active record in one readable file; generated, never edited
  overview.md                 generated from the active records; never edited
```

The plugin keeps the records themselves, with the feature's name and summary and
its checks, in a directory of its own that the scripts find
(`paths.py <hub> feature-dir`). Everything else in `.clerk-dev/` is the user's.

```
<feature-dir>/
  feature.md                  name and summary
  records/
    STORM-k3f9xa2-brainstorm-<slug>.md
    DEC-x7qa4tn-decision-<slug>.md
    BRIEF-4tn8v2c-brief-<slug>.md
    ...
  checks/
    BRIEF-4tn8v2c.CHECK-1.md             a design check of BRIEF-4tn8v2c (the design-check skill)
    BRIEF-4tn8v2c.CHECK-1/raw/<lens>.md  each lens's reply, verbatim
    SURVEY-h6w0r3m.md                    a survey of existing code (the design-check skill)
    SURVEY-h6w0r3m/raw/<lens>.md         each lens's reply, verbatim
```

`overview.md` is the feature's current state in one read, generated from the
active records (below). Ideas set aside for later live in the hub repository's
backlog, not here (below). Check files are not
records: they have no record id, are never superseded, and are
listed in the index under every record they checked. A survey is a check-style
file over code, not a record: it is listed under the record it was for, or as
paths.

Manage files only through `${CLAUDE_PLUGIN_ROOT}/scripts/records.py`: it
assigns ids, writes the frontmatter, marks superseded records, and regenerates
the index. `records.py new` creates the file with its header; add the body below the
header with Edit, never Write or a heredoc over the file, which would erase the
header and the id.

Record bodies and the overview carry diagrams as "Diagrams" in
`skills/review/tracking.md` describes.

## Rules

- **Point in time.** A record says what was true or intended on its date. It is
  written in the session that creates it, and may be edited there. After that it
  is not rewritten: a revision is a new record with `--supersedes`. The only
  later changes are its status (`discard`, `reactivate`, or superseded by a new
  record), which the script makes.
  One exception: a brief's Open items checklist tracks progress, so ticking an
  item or adding one is fine at any time.
- **Restate in full.** A record that changes any part of an active record
  supersedes it and states the whole current version: what still holds, and the
  change. No record amends another in part ("as PLAN-k3f9, except ..."). When a change
  touches one part of a large design or pieces record, restate that
  record, or first split the settled part into its own decision and supersede
  that. A brief whose piece is built (every requirement done or dropped in the
  build log; `records.py digest` marks each active brief "built: yes" or
  "built: no") is history and is not restated; a later brief that changes its
  behavior names it and the change in its Approach, and the overview treats
  that as consistent. The procedure, including
  the check before writing, is "When a record changes another" in
  `skills/feature/SKILL.md`.
- **Ids.** An id is `:<hub branch>:<KIND>-<number>`, with a random number, and
  its kind is its type's prefix: STORM (brainstorm), DESIGN, DEC (decision),
  GUIDE (guidance), PIECES, PLAN, BRIEF (brief). A rule's home is its scope:
  `:<hub branch>:GUIDE-<number>` for the feature, `<repo>:<branch>:GUIDE-<number>` for a
  branch, `<repo>::GUIDE-<number>` for the repository. "Naming ids" in
  `skills/review/tracking.md` gives the forms an id takes and where each is
  used. Parked ideas are backlog items, not records: `BL-k3f9` in the hub
  repository's backlog is unrelated to any record.
  The id is the handle in conversation ("DEC-x7qa"), in other records
  (`from:`), and in items that link to a decision.
- **Status.** `active`, `superseded` (by the record named in `superseded_by`),
  or `discarded` (with a `note`). Brainstorms have no status; they stay as
  history. "What is true now" is the code plus the active records.
- **Citations.** A citation is read through the supersedes chain: a
  superseded id stands for its successor, the active record at the end of the
  chain, which the digest names beside it. A citation whose successor still
  holds the cited point is consistent and is not restated, because restating
  it only to change the id supersedes it in turn, and every overview refresh
  would find a new round. When the chain ends at a discarded record, no active
  record holds the point. Handoffs are the
  exception, because a builder acts on the first rule it reads: a handoff
  cites the active id, so a supersede moves every open handoff that cites the
  old record to its successor, as "When a record changes another" in
  `skills/feature/SKILL.md` says.
- **Recording defects.** A recording defect is a later record that changes an
  earlier active one without superseding it, or a record that relies on a
  point its cited record's successor changed or dropped, or that no active
  record holds any more. "Recording defects" in `skills/feature/SKILL.md` says
  how to fix one.
- **Repo.** The repository the record is about, defaulting to the one it was
  written from. A feature spanning repositories keeps all its records in the
  hub; `repo` says which one each concerns.
- **Area.** Optional: a short name for the part of the problem the record is
  about, such as `auth`, `delivery`, or `data-model`. On a complex feature the
  thinking splits by capability or layer, and each area becomes its own thread
  of records; the index groups by it. There is no list of areas: they are
  whatever the records use, coined when the thinking splits. Reuse an existing
  name (`records.py areas`) rather than coin a near-duplicate. A record with no
  area is feature-wide, like the broad first brainstorm. A new record inherits
  the area of the record it supersedes, or of its `from` records when they
  share one. The area is a label, not content: retag a record (`records.py
  tag`) or rename an area (`records.py rename-area`) whenever the split turns
  out different. An area is not a piece: an area is a part of the problem you
  think about, a piece a unit of work you build and review; a brief has both.
- **From.** The records this one builds on: the brainstorms a design settles,
  the design a pieces record breaks down, the piece a brief details.
- **Short over complete.** Each record holds what a reader needs months later to
  understand the choice, and no more. Leave out a template section with nothing
  to say rather than filling it.

## Types

### brainstorm

Divergent thinking from one session about one area (or the whole feature):
ideas, alternatives, questions, leanings. Append a new one per session and
area; never revise an old one, even when it turned out wrong. That is the point
of keeping it.

```markdown
# :feat/x:STORM-k3f9xa2. Polling vs push for export status

## Context

What prompted this session, and what was already known.

## Ideas

- **Poll from the client.** Simple; costs a request every few seconds per open
  export dialog.
- **Push over the websocket.** No polling; but the websocket server does not
  know about export jobs today.

## Open questions

- Do exports finish in seconds or minutes? Decides whether polling cost matters.

## Leaning

Polling, unless exports are long. Not settled.
```

### design

The settled outcome of one or more brainstorms (`from:`): the shape of the
solution as agreed on its date. It states what was chosen; the reasons and the
rejected alternatives for each significant choice go in decisions, which the
design cites.

```markdown
# :feat/x:DESIGN-m2xq7dp. Report exports: design

## Problem

Who needs what, and why now.

## Shape

The solution in a few paragraphs or a short list: components, data flow, and
where each repository's part lies.

## Decisions

- :feat/x:DEC-x7qa4tn: poll export status with backoff
- :feat/x:DEC-xk2m9pd: exports are stored for 7 days

## Not doing

What the design deliberately leaves out.
```

### decision

One choice, with what was rejected and why. The strongest record: briefs,
reviews, and fixes defer to active decisions. To refine one, write a new
decision that supersedes it; to drop one, discard it with a note.

```markdown
# :feat/x:DEC-x7qa4tn. Poll export status with backoff

## Decision

Clients poll GET /exports/:id, starting at 1s and backing off to 10s.

## Why

Exports take 5 to 60 seconds; the websocket server has no job events today,
and adding them is a larger change than this feature.

## Rejected

- Websocket push: needs job events in the websocket server.
- Email when ready: too slow for the common case.

## Consequences

Polling load is bounded by open export dialogs; revisit if exports grow long.
```

### guidance

A rule from the user that settles choices beyond the question that prompted
it: a principle, a preference, a constraint ("capabilities wire in through
explicit lists, never a runtime registry"). It holds at one of three scopes
(branch, feature, repository), set with `--scope`, and only a feature rule is
kept in the hub and has an area. A decision settles one choice and
records what it rejected; guidance decides the next ones. Written without
being asked whenever an answer carries one (see "Guidance from answers" in
`skills/review/tracking.md`). Refined by superseding, like a decision.
Builder handoffs, lens prompts, and design checks all get the
active guidance through the file `records.py guidance` writes, and people read
it the same way: the branch's scope, then every active rule of the branch, the
feature, and the repository in full with its why and what it applies to. Superseded and discarded rules show
in `records.py list`.

```markdown
# :feat/x:GUIDE-4tn8c5r. Capabilities wire in through explicit lists

## Rule

Capabilities wire into the core through explicit lists and enums edited in
code, never a runtime registry.

## Why

Every capability is then visible by grepping one list, and a missing one fails
to compile instead of failing at run time.

## Applies to

How any capability chunk registers graders, narrowers, validators, and issue
codes; any new extension point.

## From

:feat/x:BRIEF-4tn8v2c.CHECK-1.Q-12, answered 2026-10-16.
```

### pieces

The breakdown of a design (`from:`) into pieces that can each get a brief and
be built and reviewed on their own. Each piece names its repository and what it
depends on.

```markdown
# :feat/x:PIECES-p9ws3jh. Report exports: pieces

1. **Export job** (api): create an export and run it in a worker. Depends on
   nothing.
2. **Export status endpoint** (api): GET /exports/:id. Depends on 1.
3. **Export dialog** (web): start an export and poll until ready. Depends on 2.
```

### plan

Order and sequencing across pieces and repositories, including which repository
goes first and where work is expected to loop back. Each numbered step is a
milestone: its pieces, its brief, and what is true when it is done. The
`building` skill builds one milestone at a time, so every step needs that
done line, which may say "deferred items reviewed". Replanning writes a new
plan that supersedes the old one.

```markdown
# :feat/x:PLAN-k3f9n6c. Report exports: plan

1. api: pieces 1 and 2 (:feat/x:PIECES-p9ws3jh, brief :feat/x:BRIEF-4tn8v2c), behind the `report-exports` flag.
   Done: an export can be started and polled with the flag on; api review;
   deferred items reviewed.
2. web: piece 3 (brief :feat/x:BRIEF-9bz3q1a); expect contract changes back to api from this
   exploration. Done: the dialog exports a report end to end.
3. Feature review across api and web.

## Risks to the order

- The dialog may need progress, not just done/not done, which reopens piece 2.
```

### brief

Detailed implementation notes for one piece, written for whoever builds it
(`from:` the pieces or design record). Reviews read active briefs: the
spec-conformance lens checks the change against Requirements, and the
completeness lens checks Open items, so keep both sections and keep
requirements checkable.

```markdown
# :feat/x:BRIEF-4tn8v2c. Export status endpoint

## Goal

One or two sentences.

## Requirements

1. GET /exports/:id returns status, progress, and a download URL when ready.
2. Returns 404 for an export of another tenant.

## Out of scope

- Cancelling an export.

## Baseline

The refactor to do before building, as its own commits, so the piece lands as
a small addition: helpers to extract, code to split, shapes to fix, dead code
to drop. Or "Clean: <why>" when the existing code already fits.

## Approach

Where the code goes, the patterns to follow, and the existing code and shared
library helpers to reuse or extend (with paths). Name any built brief whose
behavior this one changes, and what changes.

## Contracts

Endpoints, payloads, events, and schemas other parts or repositories rely on.
For runtime state handed to another component, when in the run it comes into
being.

## Open items

- [ ] Decide the download URL lifetime.
```

Lists inside a brief other than Requirements and Open items use plain numbers,
cited as `:feat/x:BRIEF-4tn8v2c.4` (brief, then number). Never prefix list items with an id
prefix (BL, DEFER, BUILD, MILE, PASS, Q, F, or a record type's prefix such as
DEC or BRIEF): those are the
plugin's ids for backlog items, deferred items, handoffs, milestones,
passes, questions, findings, and records.

## Ideas

Good ideas come up all the time that are not for now. Parking one keeps it
from being lost or from creeping into the current work. A parked idea is an
item of kind `idea` in the hub repository's backlog (`scripts/backlog.py`,
`<git common dir>/clerk-dev/backlog/`), scoped to the hub's branch and named
`<repo>::BL-<number>`, as `web-app::BL-k3f9xa2`:

- **Parked** (status open): the idea, where it came from (a record, a check
  question, "this session"), why it is worth having, and when to look at it
  again: a trigger rather than a date ("after the core lands", "if exports
  get slow"). An area when it belongs to one, given with `--area`.
- **Adopted** (status adopted): it became a record (a brainstorm, a decision,
  a brief, or a piece of the plan); the outcome names the record.
- **Dropped** (status dropped): it will not be done; the outcome says why.

An idea is not a rejected alternative (those stay in the decision that
rejected them) or a deferred item (a known gap with a path chosen for now,
kept in `deferred.md`; see "Deferred items" in `skills/review/tracking.md`).
Ideas are not records: they are not superseded, and parking one decides
nothing.

## The overview

Records are history, split one decision per file, which is right for drilling
in and wrong for skimming. `overview.md` is the other half: the feature as it
stands now, in one read, generated from the active records and never edited by
hand. A change of substance is a new record, after which the overview is
regenerated. Its stamp line, written by `records.py stamp-overview`, holds the time the
overview was stamped; the index and status say when it is stale.

It is written from `records.py digest` alone, and every statement in it cites
the records it comes from, so it can be checked against them. It adds no claim,
opinion, or recommendation of its own; where records disagree or leave a gap,
it says so under Open. Aim for something read in five minutes.

````markdown
# Overview: report exports

## Goal

One paragraph: what the feature is for and what done looks like (summary,
designs).

## Guidance

Each active guidance rule, one line, feature-wide first, then by area:
":feat/x:GUIDE-4tn8c5r (harness): capabilities wire in through explicit lists,
never a registry." Omitted when there is none.

## Shape

How the solution works, in a few paragraphs, from the active designs, citing
them and the decisions behind each part (:feat/x:DESIGN-m2xq7dp; :feat/x:DEC-x7qa4tn, :feat/x:DEC-xk2m9pd).

## Plan

The order of work, from plans, pieces records, and decisions that set order,
citing them. When pieces depend on each other in more than a straight line,
start with a dependency graph in a code block. Then one row per piece, in
order, so it can be skimmed: the piece, its repository, its branch or worktree
when the records name one, what it branches from, what it depends on, its
brief, and how far it is built (from the digest's Build progress). Ordering
rules and notes that fit no row follow as a short list.

```
main ──► [C] core ──┬──► [A] assertions ──► [CA] capture
                    └──► [B] bisection
```

| Piece | Repo | Branch | From | Depends on | Brief | Built |
|---|---|---|---|---|---|---|
| C core harness | api | `feat/core` | main | nothing (:feat/x:DEC-x7qa4tn, :feat/x:DEC-xk2m9pd) | :feat/x:BRIEF-4tn8v2c | 9 of 32; `api:feat/x:BUILD-9bz3e1w` stopped |
| B bisection | api | `feat/bisection` | C | C; adds `baselineTestRunId` (:feat/x:DEC-xk2m9pd) | none | not started |

- Each PR targets the branch it starts from until that merges, then main (:feat/x:DEC-x7qa4tn).

## By area

### harness

Two or three sentences on where the area stands. Then each active decision,
one line:

- :feat/x:DEC-xk2m9pd: `narrowing` is one result field, built by a ranked chain of localizers
  the core owns.

## Open

Three subsections, always with these headings (status counts their bullets),
each "None." when empty:

### Questions

Settle-first design questions first, then other open questions and open items
in briefs, one bullet each, citing the check or record.

### Gaps

What the records lack: an area with decisions but no design, a piece with no
brief that the digest does not mark built, no plan. A decision or plan step the
digest marks built is not a gap without a brief: write it under its area as
built, citing the commit, and fill the Plan table's Built cell as `built,
<sha>`.

### Disagreements

Only two kinds, one bullet each naming both sides. A recording defect (Rules):
name the record that should supersede which, and say it is to be restated in
full (":feat/x:DEC-xk2m9pd changes the frozen-contract rule of
:feat/x:DEC-x7qa4tn but does not supersede it; write a record superseding
:feat/x:DEC-x7qa4tn that restates it in full."). A real conflict for the user to decide: records,
or a record and active guidance, that cannot both hold. A built brief and a
later brief that names its change in Approach are consistent, as Restate in
full says.

## Parked

One line per parked idea, by area, with when to look again (`web-app::BL-k3f9xa2`, harness:
streaming results; when a suite runs longer than a minute). "None." when there
are none. The digest also lists adopted and dropped ideas; they are not
parked, and an adopted idea is cited by the record it became wherever that
record is described, never reported as missing.

## Explored

One line per brainstorm: what it explored (:feat/x:STORM-k3f9xa2: how to split the harness branch
into chunks).
````

When there are no areas, By area becomes Decisions, one line each.

## The hub

The hub is the worktree that holds a feature's records: the one the engineer
started in, which depends on their background. Records stay there, where they
are at hand while working.

`records.py hub <worktree>` resolves it: the worktree named on the `Hub:` line
of the workspace file (see `skills/review/workspace-manifest.md`),
or else the worktree itself. A session in any worktree of the workspace reads
and writes the hub's records through the script.

Removing the hub worktree removes the records with it. Before removing it, copy
`.clerk-dev/` somewhere to keep.
