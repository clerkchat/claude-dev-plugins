---
name: feature
description: Keep a feature's records while designing it - brainstorms, designs, decisions, pieces, plans, and briefs, grouped by the areas the thinking splits into - in the hub worktree. Use when the user says "start a feature", "let's brainstorm X", "capture this", "park that idea", "guidance: ...", "record this as guidance", "as a rule", "from now on", "let's skip that for now", "save that for later", "what ideas did we park", "split this out into its own area", "write this up as a brainstorm", "let's settle on", "record a decision", "we decided", "supersede DEC-x7qa", "break this into pieces", "make a plan", "write the brief for", "write the spec for", "what did we decide about X", or "show the feature records".
argument-hint: "[start <name> | brainstorm | design | decide | breakdown | plan | brief <piece> | list]"
effort: high
allowed-tools:
  - Bash(python3 *)
  - Bash(git log *)
  - Bash(git rev-parse *)
  - Bash(git show *)
  - Bash(git status *)
  - Read
  - Write
  - Edit
  - Grep
  - Glob
---

# Feature records

When talking to the user, follow "Talking to the user" in `skills/review/tracking.md`: the feature first, the bookkeeping last or not at all, a choice opening with its situation and a worked example, and ids named: every id (DEC-x7qa, BUILD-9bz3, BL-k3f9, PASS-7qm2, F-k3f9) is said in its short form with a gloss of what it is on its first mention in each message, including in relayed subagent reports, list items, and labels; get the short form and the gloss with `records.py names`.

Suggest a model as "The session's model" in `skills/review/tracking.md`
describes, before the first question.

If this conversation was compacted, re-read this file before going on: a
compacted skill may be cut short, and the steps it drops are the ones that
keep the work safe. Prefer `/clear` at a natural boundary to compaction; the
`checkpoint` skill writes down what is pending first.

The records, their types, templates, and rules are in `records.md` next to this
file; read it before writing the first record in a session. Files are managed
only through `${CLAUDE_PLUGIN_ROOT}/scripts/records.py`; it prints the path of
each new record with its header (frontmatter) already written; append the body
below the header with Edit, never replace the file, or the record loses its id.

Records are the user's thinking, written down. Draft them from the conversation
in the user's terms, keep them short, and show the user what you wrote in a line
or two (id, title, path), not the whole record. Never commit them.

None of this is a required sequence. A small change may have one brief or no
records at all; a large one may go round brainstorm and design several times.
Do what the user asks, and suggest a next record only when it is clearly due
(several brainstorms converging, a design with no decisions behind it, a plan
with a piece that has no brief).

## Setup first

Start the session with `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/status.py
<worktree> --setup`. It prints what the worktree is missing for feature work (a
Purpose, a hub and feature, a review workspace, workspace rows whose worktree is
missing, a plan with done lines) or "Setup: complete." Settle each gap with the
user before going on, then carry on with the request.

## Finding the feature

1. `records.py hub <worktree>` prints the hub. Records always go there, whatever
   worktree the session is in.
2. If the hub has no `.clerk-dev/feature.md`, there is no feature yet.
   Asked for a record anyway, offer to start one, proposing the branch name as
   its name.

## Starting a feature

`records.py start <worktree> "<name>" --summary "<one paragraph>"`. Draft the
summary from the conversation. Read `.clerk-dev/branch-notes.md` Purpose, and
draft it if it is missing (as `skills/review/tracking.md` describes): Purpose is
what this branch builds, the feature summary is what the whole feature is for,
and they should agree.

When the feature spans repositories, the hub is the worktree the user starts in.
Once a second repository joins, set up the workspace file as
`skills/review/workspace-manifest.md` describes, with the `Hub:` line naming
this repository, so sessions in the other worktrees find the records.

## Areas

A complex feature's thinking splits into areas, one per capability or layer.
Areas are not declared up front.

- When writing a record, give it the area the conversation is about. Check
  existing names first (`records.py areas <worktree>`) and reuse one when it
  fits; when the subject is new, propose a short name in a line ("filing this
  under a new area, `delivery`") and go on. When the subject is the whole
  feature, leave the area off. Inherited areas (from `--supersedes` or
  `--from`) are usually right; override with `--area` when not.
- When a conversation moves between areas, write one record per area rather
  than one mixed record.
- "Split this out into its own area": write a brainstorm in the new area `from`
  the record it grew out of; the old record stays as it was. When existing
  records belong to the new area, retag them with `records.py tag`.
- When areas turn out to be named or cut wrong, `records.py rename-area` or
  `tag`; they are labels, not content.
- Questions like "where are we on delivery?" read that area's records (`list
  --area delivery`) and the feature-wide ones.

## Writing each type

- **brainstorm**: during an exploratory conversation, offer to capture it when
  it reaches a pause, or when the user says "capture this". One record per
  session and area. Include the alternatives the user turned down and the open
  questions; they are what later readers need most.
- **design**: when brainstorming settles. `--from` the brainstorms it settles.
  Write a decision record for each significant choice first, and cite them.
  Before writing Shape, take in the survey items (below).
- **decision**: one choice per record, with what was rejected and why. When a
  new choice changes an earlier one, `--supersedes DEC-x7qa` and restate it ("When
  a record changes another" below); never edit the old one. When the user drops one, `records.py discard <worktree> DEC-x7qa --note
  "<why>"`.
- **pieces**: `--from` the design. Each piece names its repository and its
  dependencies.
- **plan**: order across pieces and repositories, cut into milestones: each
  numbered step is one milestone, naming its pieces, its brief, and the point
  where it is done (what works, and what a review can check). Building works
  milestone by milestone, so a plan without them is not finished. Replanning is
  a new plan with `--supersedes`. After writing a plan, show the map of where
  the work sits (`skills/review/tracking.md`).
- **brief**: one per piece, `--repo` the repository it is built in, `--from` the
  pieces or design record. Before writing Approach, read the code the
  piece will touch: the patterns to follow, the helpers to reuse or extend,
  and what to refactor first (the Baseline section; always filled, "Clean"
  with a reason when nothing needs it), and take in the survey items
  (below). Keep
  Requirements numbered and checkable, and Open items as checkboxes; reviews
  read both. When the piece changes the behavior of a brief that is already
  built, Approach names that brief and what changes ("When a record changes
  another" below). Any other list in a brief uses plain numbers, cited as
  `<brief>.4`, never with an id prefix (BL, DEFER, BUILD, MILE, PASS, Q, F, or
  a record type's prefix such as DEC),
  which clash with the plugin's ids. Every builder works from the brief, so draft it with a
  `general-purpose` subagent on `model: fable`, effort `high` (falling back to Opus at the same effort as Model fallback in the `review` skill describes):
  give it the brief template in `records.md`, the records the piece builds on
  (its pieces or plan row, the design, the decisions of its area, the
  survey items it takes in, and the guidance file `records.py guidance <worktree> --area <area> --out
  <scratchpad>/guidance-<area>.md` writes), the reference code to
  port by path, and the output path `records.py new` gave; ask it to write the
  body and list anything it could not settle from the records as open items.
  Then read it, settle what you can with the user, and edit it in this
  session. After writing the brief, show the lifecycle strip (`skills/review/tracking.md`).

Survey items are the walked items of a survey (see Running a survey in the
`design-check` skill) that the next design or brief must honor. Before writing
a design's Shape or a brief's Baseline or Approach, list the open items of each
survey (`${CLAUDE_PLUGIN_ROOT}/scripts/items.py list <survey file> --open`)
and take those that have an Instruction and whose Where falls in the code the
record covers. Cite each as `<survey>.Q-<n>`, in its canonical form, where it lands, refactors in
Baseline and traps in Requirements or Approach (both in Shape in a design), and
once the record is written close it with `items.py status <survey file> Q-<n> fixed
--ref <the record>`.

## Needs from another repository

When brainstorming, designing, or briefing in one repository turns up a shape
another repository must provide and does not today (an endpoint, a field, an
event, a schema), file it there as a `wanted:` follow-up, as "Follow-ups" in
`skills/review/tracking.md` describes: the contract is the shape and how it
differs from today's, the need is what this repository builds against, and the
item goes to the providing repository's backlog.
File it once the record that relies on the shape is written, cite that record
in `--from`, and say in one line what was filed and where ("filed BL-k3f9 in the api backlog:
wanted GET /contacts?q= to match phoneNumber"). A shape the user is still
undecided about stays an open question in the record, not a follow-up.

## When a record changes another

A record that changes any part of an active record supersedes it and states the
whole current version: what still holds, and the change. No record amends
another in part ("as PLAN-k3f9, except ..."), because that moves the merge to read
time, when the context is gone and each reader merges differently. The writer
has the most context.

Before writing any record, find the active records it changes: the area's
active records (`records.py list <worktree> --active --area <area>`) and those
its `from` cites. Supersede each one it changes with `--supersedes`, and write
the body as the complete current version, so a reader never needs the old
record to understand it. `--supersedes` takes one record: when the new record
changes several, give it the one it mostly restates, restate the others in the
body, and discard each of them with `records.py discard <worktree> <id> --note
"restated in <new id>"`.

When the change touches one part of a large design or pieces record,
either restate that whole record, or first split the settled part into its own
decision and supersede that.

Carve-out: a brief whose piece is built is history and is not restated. A brief
is built when the build log shows all its requirements done or dropped;
`records.py digest` marks each active brief "built: yes" or "built: no". A later
brief that changes a built brief's behavior says so in its Approach, naming that
brief and what changes; the overview treats that as consistent.

A record created earlier in this session may be edited freely. One from an
earlier session is not rewritten: write a new record that supersedes it, or, for
a brainstorm, a new brainstorm.

### Recording defects

A recording defect is a later record that changes an earlier active one
without superseding it, or a record that relies on a point its cited record's
successor changed or dropped. A citation of a superseded id whose successor
still holds the cited point is not a defect, since citations are read through
the supersedes chain; leave it as it is. The later record already settled the change, so fix
it when you find it (an overview refresh, a roll-up, a design check, or
reading records for any reason): write a record that supersedes the earlier
one and restates it in full with the later change folded in, and tell the
user in one line what was restated. When it is unclear what the change was,
or the two records cannot both hold, it is a real conflict: put it to the
user instead.

## Guidance

Whenever the user answers a question or steers the work, in this skill or any
other, and the answer carries a rule beyond this case, or the user writes
`guidance: ...`, record it as "Guidance from answers" in
`skills/review/tracking.md` describes: its routing says whether it is
guidance at all, and its scope where it goes (a `###` rule in the branch notes
for this branch only, a `guidance` record for the feature or one of its areas,
and a proposal first for anything wider). Say in one line what was recorded.
"What guidance have I given", "the rules for the harness": `records.py
guidance <worktree> [--area <area>]`.

When the last open question of a set put to the user is settled (a brief's or
plan's open questions, or any other skill's discussion), look back over the
whole discussion as "Lessons from a discussion" in `skills/review/tracking.md`
describes, before the next step starts. When it was a design check's last open
question, also show the lifecycle strip (`skills/review/tracking.md`).

## Parked ideas

When an idea comes up that is not for now ("cool, but later", "let's skip that
for now", "park that"), or when you set one aside yourself while scoping, park
it: `${CLAUDE_PLUGIN_ROOT}/scripts/backlog.py add <worktree> "<the idea>" --kind
idea --from <record id, check question, or "this session"> --why "<what it
would buy>" --when "<what would make it worth doing>"`, with `--area` when it
belongs to one. The scope defaults to the hub's branch, so it is a feature
idea, filed in the hub repository's backlog whichever worktree of the feature
it is said in. One line to the user ("parked as BL-m2xq"). Offer to park ideas
the conversation drops without deciding, at most once per pause, listing them
in a line each.

"What ideas did we park", "anything parked for the harness": `backlog.py list
<worktree> --parked --full`, the feature's open ideas as status counts them,
each line naming its area, with its why and when under it. When the work reaches an
idea's trigger, mention it in a line. When an idea is taken up, write the
record it becomes and `backlog.py set <worktree> BL-m2xq adopted --ref <record
id>`; when it is ruled out, `backlog.py set <worktree> BL-m2xq dropped --ref
"<why>"`.

## The overview

`overview.md` is the feature in one read, generated, never edited (format and
rules: "The overview" in `records.md`). Refresh it when the user asks ("refresh
the overview", "update the overview", "give me the big picture"), and on your
own when a conversation that wrote, superseded, or retagged records reaches a
pause: say so in one line and do it.

To refresh: write `records.py digest <worktree>` to a scratch file, and hand it
to a `general-purpose` subagent on `model: opus`, effort `high`, with the path of `records.md` (for the format
and rules) and the output path `.clerk-dev/overview.md` in the hub, asking it
to write the overview from the digest alone, citing ids for every statement.
The digest marks each brief built or not and lists every idea with its status;
the overview names an adopted idea by the record it became, and never calls
one missing. Disagreements are only recording defects (a later record that
should have superseded an earlier one, or one relying on a point a successor of
its cited record changed or dropped: name both, and say which is to be restated
in full; a citation of a superseded id whose successor still holds the cited
point is consistent) or real conflicts for the user to decide; a built brief and
a later brief that names its change in Approach are consistent, not a
disagreement.
When it returns, run `records.py stamp-overview <worktree>`, and tell the user
the path. Its report cites canonical ids; run `records.py names` on them and
say each one in its short form with a gloss in what you tell the user (the gaps and disagreements it found
especially), as "Talking to the user" requires. If the user wants something in it changed, that is a new or
superseding record, then a refresh; never edit the overview itself.
When it lists recording defects, fix them as "Recording defects" above
describes, then refresh again so the overview no longer lists them.

## Rolling up

Decisions are written one at a time, so the synthesis records (designs, plans,
pieces) fall behind unless something prompts them. After writing records,
run `records.py suggest <worktree>` and mention at most two of its suggestions,
one line each, as offers: an area with several decisions and no design (roll
them up into a design that cites them), a design older than several decisions
(supersede it with one that includes them), a decision that reads like a plan
or breakdown (file it as one, `--from` that decision), no plan yet on a large
feature. A roll-up design or plan restates what the decisions settled, citing
them; it does not decide anything new. Draft it with a `general-purpose`
subagent on `model: opus`, effort `high`, given the records it
rolls up and the template, asked to cite every decision it draws on and to
list, rather than resolve, any that do not fit together. Fix the recording
defects in that list as "Recording defects" above describes.

## Answering from the records

"What did we decide about X", "why did we do Y": `records.py list <worktree>
--active --type decision` (or the type in question, with `--area` when X is an
area), read the matching records,
and answer citing their ids. Superseded records answer "what did we think
before"; say they are superseded when quoting them.

"Show the records": `records.py list <worktree>` and show its output as it is.
