# Tracking files

What the plugin keeps between runs, beyond each run's own directory. All of it
lives under `.clerk-dev/` in a worktree, which is excluded from git through
`.git/info/exclude` and never committed. The top of `.clerk-dev/` holds only the
files the user opens (`branch-notes.md`, `review.md`, `review-feature.md`,
`pr-description.md`, `pr-discussion/`, `feature.md`, `overview.md`); everything else the plugin
keeps for itself sits in a hidden directory of its own, which the scripts reach
and the prompts never name: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/paths.py
<worktree> <name>` prints any path below. Anything else in `.clerk-dev/`, such as
the user's `notes/` or `logs/`, is the user's and is never written or removed;
only the `pr-draft` skill reads `notes/`, as background for a description. The repository's backlog of ideas,
cleanups, and follow-ups is the exception: it lives in
`<git common dir>/clerk-dev/backlog/`, shared by every worktree of the
repository and kept by `scripts/backlog.py` (Follow-ups below).

| File                      | Scope                                                                                                                                                     | Written by                                                                                                                                                                                                                                    | Read by                                                                                                                                                               |
| ------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| a review run's directory | one review run                                                                                                                                            | the review orchestrator                                                                                                                                                                                                                       | everything below; see "Run directory contents" in `SKILL.md`                                                                                                          |
| the `latest` link | link to this branch's newest review run; never a feature run                                                                                              | the review orchestrator, except feature mode's coordinating session and `--standalone` narrow runs                                                                                                                                            | fix skill, incremental review                                                                                                                                         |
| the `latest-feature` link | link to the newest feature run (`<label>-feature`), in the worktree feature mode was started from                                                         | feature mode's coordinating session                                                                                                                                                                                                           | the user, `status.py`                                                                                                                                          |
| `.clerk-dev/branch-notes.md` | what this worktree's branch is for and the user's role in it (the Role line and Purpose, plus the quoted source text the `spin-up` skill seeds); may be written before the first review | the review orchestrator, the `building` skill's setup check (drafts Purpose when missing), the user | `guidance.py`, whose file every lens, verifier, and builder handoff gets; the `building` skill's intake and the builder (Branch scope below) |
| the branch rules and the repository rules | the rules the user set for this branch only (in the worktree's ledger) and for every branch of this repository (beside the backlog, in the git common directory); one `guidance` record each, with no feature needed | `records.py new <worktree> guidance --scope branch` or `--scope repo`, from any skill recording an answer's guidance ("Guidance from answers" below); the user | `guidance.py`, whose file every lens, verifier, and builder handoff gets; `status.py` |
| `.clerk-dev/review.md` | the current review's report: a link to the newest review run's `report.md`, there once the report exists | `render-report.py`, for the run `latest` points at | the user |
| `.clerk-dev/review-feature.md` | the same for the newest feature run's report | `render-report.py`, for the run `latest-feature` points at | the user |
| `.clerk-dev/pr-description.md` | the pull request description draft, for the user to read and edit | the `pr-draft` skill, the user | the `pr-draft` skill, the user |
| `.clerk-dev/pr-discussion/` | the pull request's discussion items, one Markdown file each, for the user to read and edit before each is posted as a comment | the `pr-draft` skill, the user | the `pr-draft` skill, the user |
| the posted pull request record | the pull request posted for this worktree's branch: one line, `number<TAB>url` | `pr-posted.py record`, from the `pr-draft` skill's Post step | `lifecycle.py` (the strip's `PR posted`), `pr-posted.py` (the pull request each discussion item is recorded on and read for) |
| the posted discussion record | the discussion items posted as comments, each tied to the pull request it went to: one line per item, `file name<TAB>number<TAB>url`; only the items on the pull request the posted pull request record names count as posted | `pr-posted.py record-discussion` and `reconcile-discussion`, from the `pr-draft` skill's Post step | the `pr-draft` skill (an item posted is not rewritten or posted again) |
| `.clerk-dev/feature.md` | every active record of the feature in one readable file; only in the hub worktree | `records.py`, regenerated after each change; never edited | the user |
| `.clerk-dev/overview.md` | the feature's current state in one read, generated from the active records; only in the hub worktree | the `feature` skill; never edited | the user |
| the status marker | one `<store name> <time>` line per backlog store: the time status last showed that store's follow-ups owed here; never written on a detached HEAD | the `status` skill                                                                                                                                                                                                                     | the `status` skill (marks items made after the time as new)                                                                                                                  |
| the deferred items | known gaps with a path chosen for now: what was deferred, from where, what was done meanwhile, what is left, when to look again ("Deferred items" below) | `deferred.py`, from every skill that applies Defer | `status.py` (open count and items), the user, a plan step's "deferred items reviewed" |
| the workspace file | the repositories and worktrees of a review job across repositories; the file in the worktree where the job was set up, a link to it in every other worktree of the job | the review orchestrator's feature mode (set up with the user, see `workspace-manifest.md`), the user | feature mode, the `building` skill (clients of a changed contract), the `followups` skill (source worktrees), `status.py` (follow-ups owed elsewhere), follow-ups (consuming worktrees) |
| a feature's records | a feature's records (brainstorms, designs, decisions, pieces, plans, briefs) with its name and summary and its design checks, kept in the plugin's own place; only in the hub worktree (see `skills/feature/records.md`) | `records.py`, from the `feature` skill; the user | the `feature` skill, the review orchestrator (active records for the reviewed repository, as documents) |
| the passes log | this worktree's passes: focus, lenses, piece, mode, commit range, checklist, and pass-review result (see `skills/pass/passes.md`) | `passes.py`, from the `pass` skill | the `pass` skill, the user |
| the build log | this worktree's milestones (a plan row's ordered passes, required ones, skips) and handoffs: brief requirements covered and their status (including requirements a decision dropped from a brief), model and effort, commit and its subject (to re-find it after a rebase), questions, accepted deviations; and record entries (`Record:` a decision, plan step, or brief built directly by a commit); the only place requirement status lives | `build.py`, from the `building` and `pass` skills | `status.py` (progress per brief, next steps), `records.py digest` (the overview's Plan, and the decisions and plan steps marked built), the user |

## Branch notes

`<worktree>/.clerk-dev/branch-notes.md` says what the branch is for and whether
the user wrote it or reviews it. It holds the Role line, Purpose and, when the
`spin-up` skill seeded it, the quoted text of the item the branch was started
from; it holds no rules, which are guidance records ("Guidance from answers"
below). Format:

```
# Branch notes
Role: author

## Purpose
Drafted 2026-10-08 from the branch's changes and the first request. Edit freely.

What this branch builds: <one or two sentences>.
New in this branch (change directly, no compatibility concerns):
- <areas, paths, tables, endpoints the branch introduces>
Deployed code it changes on purpose (change with care, state rollout):
- <existing areas the branch is meant to modify>
Out of scope: <what the branch is not for>.
- 2026-10-09. Also handles X (added when the user widened the scope).
```

A branch stacked on another branch carries a Base line under the Role line:

```
Role: author
Base: feat/arrival-table
```

The Base line names the branch this one was created from, without `origin/`.
Read it with `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/records.py base <worktree>`,
which prints the base ref, its merge base with HEAD, and the branch the
worktree is stacked on; the merge base is what every skill takes as `BASE`.
Only the `spin-up` skill and `records.py base <worktree> --set <branch>` (or
`--clear`) write the line, and a session that edits the notes keeps it. It
stops holding once its branch is contained in the remote main or no longer
exists, and `records.py base` then measures against the remote main and says
why.

The Role line sits above Purpose, so Purpose and the guidance file never carry
it. Read it with `records.py role <worktree>`, which prints `author`,
`reviewer`, or `unset`, and change it only with `records.py role <worktree>
--set author|reviewer`. The role is the user's relation to the branch, and it
decides how far the plugin runs on its own:

| | author | reviewer |
| --- | --- | --- |
| A milestone's passes, pass reviews, and fixes | run to completion | pause for the user |
| An offered refactor (a builder's `refactor:` line, or a debt finding recommending "In this pull request:") | made, as its own commit | not made unasked |
| Marks suggested for unmarked findings | Fix, Discuss, Defer, Ignore | Post, Ignore |
| Subsumption review verdicts | built without asking | inventory shown, picked verdicts built |

While the role is `unset`, a skill acts as a reviewer and takes the reviewer
column. Branch scope still bounds an author's refactors, and posting to GitHub
waits for the user's yes in both roles. A finding whose `fix` starts "Discuss
first:", such as a raised edge case, is suggested Discuss, never Fix, in the
author role and Post in the reviewer role, because the branch's author rules on
it, not the reviewer. A skill that acts on the role cites this table and its
Discuss first rule and does not restate them.

Agents get Purpose and the rules of all three scopes through one file, not this
one: `guidance.py <worktree> [--area <area> | --for <BRIEF-4tn8, BRIEF-4tn8.4, or
BRIEF-4tn8.CHECK-1.Q-6>] --out <file>` writes the Branch scope rule and Purpose,
then the branch, feature, and repository rules, and that file is what lenses,
verifiers, and the builder's handoffs get as `GUIDANCE`. `--for` takes the area
of the record it names; only feature rules have an area.

Drafting Purpose when the file or section is missing:

1. Find the base: the `commit:` line of `python3
   ${CLAUDE_PLUGIN_ROOT}/scripts/records.py base <worktree>`, the merge base
   with the branch's base ref. Never use the local main.
2. Read what the branch has done: the full commit messages
   (`git log --format='%h %s%n%b' <base>..HEAD`; the newest fifty are enough),
   `git diff --stat <base>...HEAD`, and `git status --short` for uncommitted
   work. Skim the messages and the names of new files; do not read whole diffs
   to draft this. `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/preflight.py
   [WORKTREE]` prints steps 1 and 2 in one call; use it rather than running
   them one by one.
3. Read the pull request, when the branch has one: `gh pr view --json
   title,body`. A description the author wrote is the best statement of
   purpose there is; when it exists, start from it. Skip this without a word
   when `gh` is missing, not signed in, or finds no pull request.
4. Combine these with the request in hand (and, for a review, the selected
   documents). Files added on the branch, or on no remote
   main, are "New in this branch"; existing files the branch or the request
   changes are "Deployed code it changes on purpose".
5. For a fresh branch with no changes yet, draft from the request alone, and
   keep it short.
6. Write the file with the one heading and no Role line (the Role line is
   written only with `records.py role <worktree> --set`, after the file is
   drafted, because a rewrite of the file would lose an inferred role), run `paths.py ensure <worktree>` (it creates `.clerk-dev/` and its
   `.git/info/exclude` entry), and say in one line that it was drafted and where. Do not wait for
   approval; the user edits it when it is wrong. The one exception is an
   interactive review: it shows the draft and asks the user to check it before
   any reviewer runs (Branch notes first in the review skill).

Inferring the role, when the notes are drafted or a skill reads the role as
`unset` (a file `spin-up` seeded has the line already, and while the line
exists nothing infers it again):

1. Take the evidence `preflight.py` prints on its Role line, and let the first
   of these that exists decide: who opened the branch's pull request (the user
   points to `author`, someone else to `reviewer`); a pull request the plugin
   posted (`author`); who wrote most of the branch's commits since the merge
   base (the user, `author`; someone else, `reviewer`). Commit evidence that is
   a tie, cannot be matched to the user, or could not be listed decides
   nothing. No evidence at all (no commits since the merge base) is `author`.
   The evidence conflicts when a later item points the other way from the one
   that decides, and also when the only evidence is commit evidence that
   decides nothing.
2. Write the line with `records.py role <worktree> --set <role>` and say it in
   one line with the evidence it rests on ("Role: reviewer, since the pull
   request was opened by someone else; say so if you wrote this branch").
   Ask only when the evidence conflicts, and leave the line unset until the
   user answers; a headless session never waits, so it leaves the line unset
   and goes on. While the role reads `unset`, a skill acts as a reviewer. An
   interactive review shows the role with the Purpose it already asks the user
   to check.
3. The user changes the role by editing the line or by saying so; the session
   then sets it with `--set` and says so in one sentence.

Keep Purpose to about fifteen lines. When the user widens the scope in
conversation ("also handle X"), add a dated line rather than rewriting it, and
say so in one sentence.

## Branch scope

A feature branch usually builds something new that is not deployed yet, next to
existing code that is live. Purpose says which is which, and the plugin's work
follows it: reviewers judge the diff by it (see `GUIDANCE` in the
`review-protocol` skill), and every item the `building` skill's intake sends
decides how to change code by it. Code is on one of three sides:

- New in this branch: listed under Purpose as new, or introduced by the
  branch's own commits and absent from the remote main. Change it directly, with
  no backward-compatibility shims, deprecation paths, or dual reads and writes.
  Edit migrations the branch added in place rather than adding follow-up
  migrations; there is no deployed data. Clients of the new code (frontends,
  other services, agents) are not deployed either and will be updated to match:
  when a change breaks one, make it anyway and file a follow-up in the client's
  backlog (see Follow-ups).
- Deployed code Purpose lists as changed on purpose: change it carefully and
  minimally, and state its rollout considerations: old and new code running side
  by side, in-flight jobs, existing data, and clients not redeployed with this
  change.
- Deployed code Purpose does not cover (live execution paths, shared entities,
  APIs other teams or services use, migrations that already shipped): a fix
  does not change it. Propose the change and its rollout considerations to the
  user instead. When the user approves, add the area to Purpose under "Deployed
  code it changes on purpose" with a dated line, then make it.

When it is unclear which side some code is on, check whether it exists on the
remote main (`git log` or `git diff` against the merge base), and ask the user
if still unsure.

## Follow-ups

A follow-up is created where the work has to happen, not where it was caused.
It states a contract and a need, never the change to make in the receiving
repository or its size, since the sender cannot see the receiving code. The
contract takes one of two forms:

- `changed: <old to new>`, from a provider to its consumers: the endpoint,
  event, or schema as it was and as it is now. The need is the behavior the
  consumer must now handle. Contract `changed: GET /reports/:id/download: took
  no parameters, now requires the exportId that POST /reports/:id/exports
  returns`; need "a download poll without exportId is now refused with 400".
- `wanted: <shape, and how it differs from today>`, from a consumer to its
  provider: the shape it needs. The need is what the consumer is building
  against. Contract `wanted: GET /contacts?q= matches phoneNumber too; today it
  matches name only`; need "contact search sends phone digits as q and expects
  the matching contacts".

The need is never the receiver's action: "show the number on the contact card"
is the receiving repository's call. The receiving session sizes the item and
routes it through intake (the `building` skill).

A follow-up is an item of kind `followup` in the backlog of the repository
that owes the work, whatever its scope (`scripts/backlog.py`, one store per
repository in `<git common dir>/clerk-dev/backlog/`). When a fix in the api
changes a contract the frontend consumes, the item goes into the frontend
repository's backlog, with the need as the title, the source commit as
`--origin`, and the contract as `--contract`:

```
backlog.py add <this worktree> "A download poll without exportId is now refused with 400" \
  --kind followup --repo web-app --scope <the web-app worktree's branch> \
  --origin "api 7c1e2ab" \
  --contract "changed: GET /reports/:id/download: took no parameters, now requires the exportId that POST /reports/:id/exports returns" \
  --finding F-k3f9
```

It prints the item's id, `web-app::BL-k3f9xa2`, qualified with the owing
repository's name.

A builder's `follow-ups:` line and a finding's `follow_up` field carry one
follow-up per line as `<repo>: changed|wanted: <contract>; needs: <behavior>`:
the item goes to `<repo>`'s backlog, the part after `; needs:` is its text,
and the part between `<repo>: ` and `; needs:` is its `--contract`.
A line not in that form (no `changed:` or `wanted:`, or no `; needs:`) is
not filed as written: restate it in the form from the rest of the report or
finding, or ask the builder for it, as a malformed report is sent back.

Find the owing repository's worktree in the workspace file (`paths.py <worktree>
workspace`; see
`workspace-manifest.md`) and scope the item to that worktree's branch (`git -C
<its worktree> branch --show-current`). When the file is missing or does not
list the owing repository, file it by name through the registry with `--repo
<name> --scope new`, for whoever takes it up next. When the registry does not
name the repository either, `backlog.py add` refuses in one line; say so, and
file nothing. Nothing moves when a worktree for the owing repository appears
later: taking the item up is a rescope to that branch. A rescope onto a branch
adds a dated line naming the item to the Purpose of the worktree that has the
branch checked out, unless Purpose already names it outside its "Out of
scope" line, because building and review read the branch's scope from Purpose.
When it cannot (no worktree has the branch, or its notes have no Purpose), it
warns; pass the warning on to the user. A rescope off a branch takes that
dated line back out of the branch's Purpose and leaves lines the user wrote.

The item's short form (`BL-k3f9`) is the handle in conversation, with its
canonical id (`web-app::BL-k3f9xa2`) in what a session passes between commands.
Each item has an instruction and a status (see Items below). For
a follow-up, "done as written" and `Fix as recommended` mean meeting the need
as intake sizes it. Refine (investigate, then set one of the others) is the
instruction for an item whose need is unclear against the local code. The user
sets one by saying so ("refine BL-k3f9", "ignore BL-m2xq, the web app dropped that
screen"), which is recorded with `backlog.py instruct <worktree> BL-k3f9 "Refine"
[--note "..."]`. The `followups` skill works the open items by their
instructions, one handoff and one commit each, and closes each with
`backlog.py set <worktree> BL-k3f9 done --ref <sha>`, or `set <worktree> BL-k3f9
dropped --ref "<reason>"`; deferring one is `backlog.py rescope <worktree> BL-k3f9
new`, which leaves it owed as new work. Close one by hand the same way when
the user says it is done.

Readers:

- Every review run writes the follow-ups its branch owes, each with its
  origin, contract, finding, and instruction (`backlog.py list <worktree>
  --owed --full`, as printed) to
  `<run>/followups.md` (`<run>/followups-<repo>.md` per repository in feature
  mode) and adds that file to `DOCS` when it has items. The completeness lens reports open items the diff should have
  addressed and items the diff addressed without closing.
- Feature mode passes every repository's run file to the cross-repo lens, which
  checks that each open item's contract change is matched by the consuming diff.
- The report's "Not reviewed this run" section, and the feature report's
  per-repository blocks, give the open count.
- The `review-triage` skill offers to do open items before any fix, then checks
  the open findings against commits made since the review (`stale-findings.py`):
  a finding a follow-up resolved is marked fixed, and one whose recommendation
  no longer fits moves to discuss. Judgments are remembered in the run's
  `stale.tsv`, so the same commits are not judged twice.
- The `followups` skill gives each handoff the open findings in the files
  it will change, as context, and notes on a finding when the follow-up's
  contract overrides its recommendation.

## Cleanups

A cleanup is an item of kind `cleanup` in the backlog: code a change added that
is meant to go away, such as a feature gate, a compatibility branch, or a
deprecated shim. `removes` is a literal key the way it appears in the source (a
flag key, an enum member, a function or module name), which `backlog.py check`
searches for with `git grep -F`; `add` refuses a key that is not in the
worktree's HEAD and records `matched` when it is, and `check` greps only items
with `matched`, showing the rest by their trigger as not checkable. `trigger`
is the condition for removing it that the plugin cannot check ("once every
client sends exportId").

When a review's rollout lens or a builder's report says a change adds one, offer
in one line: "file a cleanup to remove `<key>` when <condition>?" On yes, file
it in this worktree's repository's backlog, the repository whose code it
removes:

```
backlog.py add <worktree> "Remove <key>" --kind cleanup --scope new \
  --removes <key> --trigger "<condition>" --from <source>
```

with `--body <file>` holding what the removal involves when the source says.
The source is `<run> rollout` for a review's line, the `<handoff>` id for a
logged handoff, else the handoff's source item (the `<finding>` id for a
finding, the follow-up's `<item>` id, "this session" for a request). On no, nothing is filed.
The `review-triage` skill makes the offers for a review, the `building` skill
for a handoff.

## Guidance from answers

When the user answers a question (a design question, a builder's stopped
handoff, a finding to discuss or a fix to adjust, a follow-up to refine, a pass
item), the answer often carries guidance: a rule that would settle other
choices the same way, beyond this one. Record it without being asked, where
the routing below sends it, and say in one line what the rule says and how far it reaches, as "Talking to
the user" describes, so the user can correct the scope or the wording.

Recognize it two ways:

- **Explicit:** a line or message starting `guidance:` (any case), optionally
  with a scope, `guidance (branch): ...`, `guidance (repo): ...`, or
  `guidance (harness): ...`. Always
  record it, in the user's words: at the scope given when the routing below
  finds it is guidance, and where the routing sends it otherwise, saying so.
- **Implicit:** the answer states a rule rather than a one-off: "always",
  "never", "prefer", "in general", "as a rule", "we don't", "from now on", or
  reasoning that would decide other cases too ("because the core should not
  know capability names"). Record it, and phrase the rule so it stands without
  the question.

Route it before picking a scope. Ask these in order, and take the first that
fits:

1. Would the sentence still be true for a different feature? It is guidance.
   Pick its scope, narrowest first. The first three are rules, each a
   `guidance` record written without asking with `records.py new <worktree>
   guidance "<rule>" --scope <scope> --from <the question>` (the body as in
   `skills/feature/records.md`):
   - this branch (`--scope branch`): kept in this worktree's ledger;
   - this feature, or one of its areas (`--scope feature`, the default, with
     `--area <area>`): kept in the hub;
   - this repository (`--scope repo`): a rule about this codebase that would
     hold on any branch of it, which includes "looks wrong but is intentional
     here, do not report"; kept beside the backlog, so every worktree of the
     repository reads it;
   - all the user's work: the user's own CLAUDE.md; propose the line and ask
     first;
   - the team: the plugin itself, such as the `writing-code` skill; propose it
     and ask first.

   When rules of two scopes disagree, the narrower scope holds (branch over
   feature over repository), so a branch rule can be an exception to a
   repository rule.

   State a rule so it stands without the question that prompted it, and in the
   terms of the work, not of one file or symbol. When a rule is several weeks
   old, or names code that no longer exists, ask whether it still applies
   before relying on it. Never record anything the user did not say.
2. Does it describe what the product does or must do? A requirement in the
   brief, or a decision when it was chosen among alternatives.
3. Does it fix the shape of something between components (a type, a route, an
   event, a table another part reads)? A decision, or the brief's Contracts.
4. Does it say what may change on this branch, or how carefully? Purpose, as a
   dated line under "New in this branch" or "Deployed code it changes on
   purpose".
5. Is it a fact about branches, repositories, or worktrees? The review
   workspace manifest (`workspace-manifest.md`) or the feature summary.
6. Does it settle this question only? The question's own outcome or notes.

When unsure, record it as a decision, and say so in the confirmation line so
the user can redirect it.

When the user redirects where something was recorded ("that is a branch rule,
not a decision"), fix it the usual way: supersede, discard, or move it to the
place the routing gives, with a note starting `rerouted:` that says where it
went (`rerouted: to branch guidance`). The note is the discard's `--note`, or
a line in the body of the superseding record. Status counts these notes, so how
often the routing sends answers to the wrong place can be judged.

Promoting a rule to a wider scope (a branch rule the user wants for the whole
feature or the repository, a rule for all their work) retires the narrower
copy, saying "promoted to <where>". When the wider scope is a rule store, the
new rule supersedes it (`records.py new <worktree> guidance "<rule>" --scope
repo --supersedes GUIDE-4tn8`); a new rule at a wider scope than the one it
supersedes is what makes it a promotion. When the wider place is the user's
CLAUDE.md or the plugin, the rule is discarded with that note (`records.py
discard <worktree> GUIDE-4tn8 --note "promoted to <where>"`). Refining a rule is
a supersede and retracting one is a discard, at every scope.

A supersede never goes to a narrower scope, and `records.py new` refuses one,
because the wider rule's store is shared beyond the narrower scope: a branch
rule superseding a repository rule would retire it for every worktree while
the branch rule dies with this one. An exception for this branch or feature is
a new rule beside the wider one, recorded without `--supersedes`; the narrower
scope holds where they disagree. Moving a rule to a narrower scope ("that is a
branch rule, not a repository rule") is a discard of the wider rule with
`--note "rerouted: to branch guidance"` followed by a new rule at the narrower
scope.

Nothing the plugin records goes to Claude's memory. Memory is for preferences
about how sessions behave, not for rules, decisions, or scope.

When new guidance refines or contradicts an active one at the same or a wider
scope, supersede it rather than add a second, restated in full as "When a record changes another" in
`skills/feature/SKILL.md` describes. When it contradicts an active decision, record the guidance
and say which decision it bears on; the user decides whether that decision
changes. The line to the user gives the rule's id and its scope: "Recorded as
feature guidance GUIDE-4tn8 (harness): capabilities wire in through explicit
lists. Say if it is narrower than that." For a branch rule: "Recorded as branch
guidance GUIDE-5s2p: do not report naming findings in generated files. Say if
it reaches the whole feature."

### Lessons from a discussion

A discussion is a set of questions put to the user together: a brief's or
plan's open questions, a design check's walk, the triage's discussions, a
stopped handoff with several questions, a pass's open items. When its last
question is settled, and before the next step starts (a build, the next
handoff, the next pass), look back over the whole discussion once for guidance
no single answer stated. This is the only time it happens; the rules above
still record what an answer states as it comes.

1. Gather the candidates. Look for:
   - reasons the user gave that would decide other cases ("both humans and
     agent-swarm read these reports");
   - choices against a draft's or a decision summary's recommendation, and what made the
     recommendation wrong;
   - guidance or decisions cited during the discussion, and whether the outcome
     honored them or showed their limit (a rule cited against the option the
     user chose);
   - gaps in the records the discussion exposed: a decision the built code no
     longer matches, a term no record defines.
2. Check each against the active guidance and decisions (`guidance.py
   <worktree>`, and the decisions the discussion touched). Say which it is:
   - **new:** nothing active says it;
   - **extends:** an active rule says part of it; widen that rule;
   - **conflicts:** an active rule or decision says otherwise, or was applied
     past its reason; propose superseding it with the limit stated, or keeping
     it and treating this as a one-off, and recommend one;
   - **records gap:** not guidance; say where the routing above sends it and
     when (now, or a record update already planned).
3. Propose them in one message: each as a rule that stands on its own, its
   scope from the routing above, its kind from step 2, and for a conflict the
   options with the recommendation first. Keep it to what would decide a
   future case; drop observations that only explain this one.
4. Record what the user accepts, in the words they settle on, through the
   routing above, and say in one line each what was recorded. Then start the
   next step.

These are inferred, not said, so propose them and wait; never record one
unasked. When nothing generalizes, say so in one line and move on. When the
user says to skip it ("no lessons", "just build"), skip it without a word.

## Talking to the user

The user works at the level of the feature: what it does, the choices in it,
the rules they set, and what needs their judgment. The plugin exists to take the
inventory off their hands, so the conversation is about the feature, and the
inventory stays out of it unless they ask.

- Lead with the substance: what changed in the feature or the code, what was
  decided, what is open, and what you need from them. Say it in the feature's
  own words ("the voice runtime now hangs up cleanly when the caller drops"),
  not the plugin's ("PASS-7qm2 done, BUILD-9bz3 closed, DEC-x7qa stamped").
- Bookkeeping gets at most one short closing line, and only when the user
  might want to correct it: a rule recorded from their answer, a decision
  written down. Say what it says and its reach, not the
  mechanics ("Noted as a rule for the voice runtime: no retries on hangup."),
  never the file, the record kind, a script, or the steps taken. Routine
  writes (stamps, statuses, logs, progress, checkpoint notes that only restate
  the conversation) go unmentioned.
- Every backlog item filed since the last summary (an idea, a cleanup, or a
  follow-up, in any repository's backlog) is listed in the next summary, after
  the substance. Keep the id each `backlog.py add` printed, and list them all
  with one `backlog.py table <worktree> <id>...`, which prints one table
  across repositories. The ids select the rows because the backlog is shared
  with other sessions, so a table chosen any other way can show their items
  as this session's. It is a table even in a short answer, because a
  one-line mention scrolls past and the user cannot check or redirect an item
  they missed.
- Use the plugin's vocabulary (pass, piece, brief, handoff, milestone, record,
  item, lens, area, overview) only when the user needs it to steer the work, and then in
  plain words ("the edge-cases work on the voice runtime", not "PASS-7qm2"). If the
  user has to ask what a label means, the message should not have needed it.
- Drop an id whenever it adds nothing to what the user will do next. Keep it
  when they are likely to refer back to it ("fix F-k3f9"), and then name it as
  below.
- Short and in prose. No tables or headings for a short answer; a list only
  for things the user will pick from or tick off, or for the map of where the
  work sits below.
- A choice put to the user (from a finding, design work, a plan, a brief, a
  stopped handoff, anywhere) opens with its situation and a worked example,
  and "short and in prose" does not apply to it. By the time a choice comes
  up you have worked through steps the user has not followed, so without
  these the question arrives in your working terms and the user has to ask
  for both. The situation says what this part does today, why the question
  came up now, and names things in plain words rather than your working
  names; a code snippet or the runtime context goes in when it shows what
  words would not. The worked example is one concrete case played through each
  option, so the user sees what each option does to it, not only an example
  of the problem. A trivial choice, settled in one line, gets one sentence of
  situation and no example.

### The next step after committed work

When a unit of work that committed code ends (a handoff or a queue in
`building`, a pass, a fix, the follow-ups, the triage's fix queue) and the
message offers a next step, take the step from the branch's review state,
printed by `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/status.py <worktree> --focus
review --no-mark`. An improvised next step is how a branch gets pushed
unreviewed, because pushing or a pull request description is the obvious guess.

- Commits no review has read, no review at all included: say plainly that the
  branch is unreviewed, and offer the review status prints as the next step.
  Never offer a push, a pull request description, or a pull request.
- Every commit reviewed, but the fix or discussion queue is not empty: offer
  the triage.
- Every commit reviewed and both queues empty: a pull request description
  (`pr-draft`) or a push may be offered, naming the source items still open:
  the branch's backlog item while it is not done, and findings open in Fix
  before merging.

Inside a milestone with passes left, the next pass is the next step, as
Milestones in the `building` skill says. Pushing, merging, and pull requests
stay the user's call; this rule only says what a message may offer.

### The session's model

The `deliberate`, `feature`, and `design-check` skills hold the dialog in the
session, so the session's model weighs what the user decides, and a skill
cannot switch it: a skill's `model:` frontmatter applies only when the user
types its slash command. Their `effort: high` frontmatter applies however they
start, so the suggestions name only the model. Suggest a model, once per conversation for each case,
before the skill's first question, as a blockquote of its own so it stands
apart from the prose around it:

- On Sonnet or Haiku, when any of the three starts:

  > **Model:** this weighs a design choice; Opus or Fable will serve it better (`/model`).

- On Opus, only when `feature` starts a brainstorm or a design, since that
  thinking happens in the conversation itself and no subagent can prepare it:

  > **Model:** this design work steers what gets built; Fable will serve it better for this stretch (`/model`), then back to Opus.

- On Fable, when `feature` moves on from a brainstorm or a design, or when
  `building` or `review` starts:

  > **Model:** the design stretch is over; Opus will serve the rest at a lower cost (`/model`).

Say nothing otherwise: on Opus the `deliberate` skill's prep already runs on
Fable, and moving the whole session there raises the cost of everything else
in it.

### Where the work sits

When the work moves to a new place in the plan, the message that says so
shows where the work now sits in the whole feature. Print it with
`python3 ${CLAUDE_PLUGIN_ROOT}/scripts/status.py <worktree> --map` and show
its output as it is: the lifecycle strip, then a header line naming the feature, the repository, and
the worktree; this worktree's plan steps (or pieces, with no plan) in the
feature's own words and without ids, each marked done `[x]`, current `[>]`
with what is happening on it, or not started `[ ]`; one line for each other
worktree of the feature; and a last line counting the follow-ups owed here
and the feature's parked ideas.

```
where-the-work-sits · design ✓ · build 2/4 (milestone 2)
where-the-work-sits · claude-dev-plugins (feat/where-the-work-sits)
  [x] map draws from the feature's worktrees
  [>] skills cite the map at their moves  <- building and status
  [ ] status order fits the map
  api (feat/where-the-work-sits): 2 of 4 steps done
  owed here: 1 follow-up · parked: 2 ideas
```

Fill in what is happening on the `[>]` line when the script cannot know it.
When the script prints nothing, there is no map. The moves that show it:

- building: a milestone or piece finishes and the next starts, and a session
  resumes building;
- status: always, at the top of its output;
- spin-up: the new worktree's map;
- feature: a plan is written or superseded.

Everything else, passes and review triage included, keeps its one-line
updates with no map.

### The lifecycle strip

One line of where the feature stands across its stages, each with its own
count. Print it with `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/lifecycle.py
<worktree>` and show its line as it is; add `--run <label>` when the user named
a review run. When it prints nothing, show nothing. The map above opens with
the strip, so a message that shows the map does not run this too. Skills say
where it shows: after a brief or plan is written, a design check settles, a
brief's first handoff is read, a milestone starts or the last one completes, a
pass review ends, review and triage finish, and a pull request draft or
posting.

### Diagrams

Whatever is written for a person (a message, a record, the overview, a review
report, a PR description) carries diagrams beside the prose they illustrate,
wherever a picture shows something faster than words: how parts connect, what
passes between them, the order things happen in, how options differ.

- Draw them yourself from what you understand now. They are snapshots, like
  the prose around them: never maintained, and replaced along with the document
  that holds them. Nothing cites a diagram as evidence.
- Keep each one focused on a single idea. Several small diagrams beat one that
  covers everything.
- In files, use mermaid. In the conversation, draw ASCII, since mermaid source
  is not rendered there.
- Lay mermaid out top to bottom unless the diagram is only a few nodes wide:
  renderers shrink a wide diagram to the page width until it is unreadable.

### Naming ids

A branch is not renamed once ids exist, because an id carries its branch and a
renamed branch would leave them pointing at no branch.

An id has one canonical form, `<repository>:<branch>:<KIND>-<number>`, with the
number a random seven characters, and it has three homes. The home is where the
thing is kept, and the part of the form that names it is left empty:

- A backlog item belongs to a repository: `web-app::BL-k3f9xa2`. So does a
  repository rule: `web-app::GUIDE-k3f9xa2`.
- A record, a design check, or a survey belongs to the feature, whose slot holds
  the hub's branch: `:feat/x:DEC-x7qa4tn`. So does a feature rule:
  `:feat/x:GUIDE-4tn8c5r`.
- A handoff, milestone, pass, or deferred item belongs to one worktree:
  `web-app:feat/x:BUILD-2c8v5kd`. So does a branch rule:
  `web-app:feat/x:GUIDE-5s2pd9y`.
- A finding belongs to the worktree its run reviewed, `api:feat/x:F-k3f9xa2`,
  except that a feature-mode run's findings belong to the feature,
  `:feat/x:F-k3f9xa2`.

A part of a thing keeps a counted number after the id: `:feat/x:BRIEF-4tn8v2c.4`
is requirement 4 of a brief, and `:feat/x:BRIEF-4tn8v2c.CHECK-1.Q-6` is a question
of its first design check.

Files and command output hold the canonical form: records, check files, logs,
reports, and what a script prints, so a session can hand any id a command
printed back to any command as it is. A branch name may hold characters a shell
reads, so put an id in single quotes in every command a session builds. Commit
messages carry none.

An id said to the user is in its short form, the kind and the first four to
seven characters of the number that tell it apart from the feature's other ids
(`DEC-x7qa`, `BUILD-9bz3`, `BRIEF-4tn8.4`, `F-k3f9`). On its first mention in a
message it is never bare: lead with what it is and give the id after it ("the
chunk plan (PLAN-k3f9) allows independent improvements as PRs ahead of the core
chunk (C)"), or follow the id with a gloss of two to six words ("PLAN-k3f9 (the
chunk plan)"). Later mentions in the same message may be bare. This covers
record ids (PLAN-k3f9, DEC-x7qa), requirements (BRIEF-4tn8.19), checks and their
questions (BRIEF-4tn8.CHECK-1.Q-12), plan pieces (S, C), handoffs and milestones
of the build log (BUILD-9bz3, MILE-2c8v), passes (PASS-7qm2), backlog items such
as ideas and follow-ups (BL-k3f9), deferred items (DEFER-5s2p), and findings
(F-k3f9).

Get the short form and the name with `records.py names <worktree> <id>...`
rather than opening files. It takes an id in any form and prints one line per
token, `<short form>: <name>` ("DEC-x7qa: decision: Poll export status"). A
token that names several ids prints `<token>: more than one id: <id> or <id>`,
and one that names nothing of the feature prints `<token>: unknown`. A gloss
says what the thing is, not all it says; a rule's gloss says its scope ("branch rule: ...",
"repository rule: ..."), because the short form drops the home that tells it.

The user may type an id in any case, without the dash, or with only a prefix of
its number ("dec-x7qa", "DECx7qa", "BUILD-9bz3"). A prefix of the number needs
at least four characters, so a short counted number from the old id form names nothing.
Hand what they typed to the command as typed; the command resolves it, except
that a finding's id is passed as a script printed it, never a bare number the
user typed. When a command or `names` reports
that the text names several ids, put them to the user, each with its name, and
let them pick. An id outside the feature, such as another repository's backlog
item, has no name here and is written in its canonical form.

The kinds are STORM (brainstorm), DESIGN, DEC (decision), GUIDE (guidance),
PIECES, PLAN, BRIEF, PASS, BUILD (handoff), MILE (milestone), DEFER (deferred
item), BL (backlog item), SURVEY, and F (finding). A kind names the type but is
not a gloss: an id still needs one.

The rule holds in every case, the ones where it slips most included:

- Each message stands alone. An id glossed in an earlier message is glossed
  again in this one; the user may have cleared, scrolled, or switched sessions.
- Relayed text counts. A subagent's report (an overview refresh, a design
  check, a builder, a lens) cites canonical ids by design; rewrite it in the
  short form with glosses before passing it on, never paste it through.
- Ids used as labels count. A bullet or heading that leads with "DEC-x7qa vs
  DEC-k3f9:" or "BUILD-9bz3:" is a first mention; gloss it there ("DEC-x7qa
  (production edits only without runtime effect) vs DEC-k3f9 (small, safe
  changes allowed):").
- Lists and counts count ("guidance GUIDE-4tn8 and GUIDE-m2xq to GUIDE-p9ws"):
  gloss each id, or replace the list with what the records are about when the
  ids add nothing.

Scripts whose output is shown to the user (`status.py`) put ids in the short
form and gloss them themselves with `records.py`'s `gloss`. Before sending a
message that mentions any id, run `records.py names` on every id in it you have
not glossed, and check the draft for bare ids.

The plugin's scripts (`records.py`, `status.py`, and the rest) are tooling,
not something the user runs: never name them to the user. Point to what to
say instead ("what guidance have I given", "what ideas did we park").

Files keep their ids in the canonical form, and the rule is for conversation.

So rather than:

> Seams 1 and 2 don't need a chunk. PLAN-k3f9 already allows "independent
> improvements may become PRs ahead of C", so they're main PRs, like S.

say:

> Seams 1 and 2 don't need a chunk. The chunk plan (PLAN-k3f9) already allows
> "independent improvements may become PRs ahead of" the core harness chunk
> (C), so they're PRs to main, like the sandbox change (S).

## Items

Review findings, follow-ups, and design-check questions are all items, and use
one vocabulary in two layers. Findings keep their cards and `status.tsv`;
follow-ups (`BL-k3f9`) are backlog items kept by `scripts/backlog.py`, which
records their instruction in this vocabulary and gives them the statuses of
their kind (owed, in-progress, done, dropped; Follow-ups above); deferred items
(`DEFER-5s2p`) and design questions (`Q-3`) are checkbox lists read and written by
`scripts/items.py` (`deferred.py` builds on it).

Instruction, what to do; blank means not decided yet (a follow-up with none is
done as written):

- `Fix as recommended`: do what the item recommends.
- `Fix as noted`: do it as the note after the colon says ("Fix as noted: use
  the banner, not a toast").
- `Discuss`: talk it through with the user before anything else happens.
- `Defer`: not now. What it does depends on the source. A finding, design
  question, pass item, or handoff gets a deferred item, added with
  `deferred.py add <worktree> "<what>" --from <source> --path "<what was done
  for now>" --open "<what is left>" [--revisit "<when to look again>"]`, where
  the source is the finding (`F-k3f9`), question
  (`:feat/x:BRIEF-4tn8v2c.CHECK-1.Q-6`), pass item (`<pass>.4`), handoff
  (`web-app:feat/x:BUILD-2c8v5kd`), or "this session" ("Deferred items" below
  says what they are), copied from the command that printed it, and its status
  becomes `deferred` with its Outcome naming the new deferred item's canonical
  id (`api:feat/x:DEFER-5s2pd9y`):
  - Finding: `render-report.py --set <finding>=deferred:<ref>`.
  - Design question: `items.py status <file> Q-3 deferred --ref <ref>`.
  - Pass item: `passes.py done <worktree> <pass> 4 --na "deferred, <ref>"`.
  - Finding sent to the backlog, on the user's spoken request ("send it to
    the backlog, as a cleanup"; a ticked Defer with a note naming the backlog
    does not count): nothing was done for now, so no deferred item. Write
    the finding's context, steps, impact, and recommendation from `merged.md`,
    with `overrides/<merged id>.md` laid over it, to
    `<run>/backlog-<merged id>.md`, then `backlog.py add <worktree> "<the
    finding's title>" --kind idea|cleanup --scope new --from <finding> --body
    <that file>`. For a cleanup add `--removes <a literal key as it appears in
    the source>` (asked for in one line when the finding names none) and
    `--trigger "<condition>"` when the discussion named one. Then one render with `--instruct
    <finding>=defer:<ref>`, which also sets the status to `deferred` with the item
    id as the outcome; never `--set` it too. Leave `--scope` out when the user
    names the feature, so it defaults to the hub's branch. Pass `--repo NAME`
    only when the user names another repository: the item id is then
    `<repo>::BL-k3f9xa2`, and when the registry does not name the repository
    `backlog.py add` refuses in one line; relay it and leave the finding as it
    was.
  - Follow-up (`BL-k3f9`): hand it to new work instead, `backlog.py rescope
    <worktree> BL-k3f9 new`; it stays owed in the backlog, with no deferred item.
  - Survey item (`SURVEY-h6w0.Q-3`): park an idea, since nothing was done for
    now: `backlog.py add <worktree> "<what>" --kind idea --from <survey item>
    --why "..." --when "..."`, then `items.py status <survey file> Q-3
    deferred --ref <item>`, and no deferred item.
- `Ignore`: not at all; the status becomes `wont-fix` (`dropped` for a backlog
  item), with why.
- `Post`: send it to the pull request's author as a comment on the user's
  pending GitHub review; the note steers the text or names where it goes ("Post:
  as a question, on `src/a.ts`"). Findings only. The card gets a Posted block
  holding the text that goes out, which the user edits in the report; the
  status stays as it is. The `review-triage` skill's posting pass drafts,
  previews, and posts, each step on the user's yes.
- `Refine`: investigate first (read the source change and the local code),
  propose a concrete fix or a reason not to, as the `deliberate` skill does,
  then set one of the others. Follow-ups and design questions only; a
  finding's author is a lens in this repository, and Discuss covers it.

A credit (a finding from the credit lens: something the change does well,
worth telling its author) takes only `Post` and `Ignore`, and has no status:
`Ignore` there means only "do not post it", with no reason, and changes no
status.

Status, where it stands: `open`, `in-progress`, `fixed`, `wont-fix`,
`deferred`. The box is ticked exactly when the status is one of the last three.
`Outcome` holds what closed it: a commit (`in 1a2b3c4`), a decision record
(`:feat/x:DEC-x7qa4tn`), or a reason. A design question is `fixed` when its answer is recorded.

## Deferred items

A deferred item (`api:feat/x:DEFER-5s2pd9y`, kept by `deferred.py`) is a
known gap with a path chosen for now, not an idea: ideas are good things for
later, a deferred item is something this work already knows is missing. Its
fields are From (the source), Path (what was done for now), Open (what is left
to decide or do), Revisit (a trigger, such as "after the brief's first draft"), Added,
Instruction, Status, and Outcome.

It closes in one of two ways: `fixed`, with the commit that closed the gap
(`deferred.py close <worktree> <deferred item> --ref <sha>`), or `wont-fix`, with the reason
(`--status wont-fix --ref "<why>"`). `deferred.py reopen` puts one back. A plan
step's done line may say "deferred items reviewed", meaning every open item was
looked at when the step ended: closed, or revisited with a new trigger.

## What stays the user's

Untracked files in the worktree, such as personal notes, drafts, and scratch
specs, are the user's own. Reviews do not read them, and fixes never stage or
commit them. The plugin's own files are only the ones it
keeps under `.clerk-dev/` (see the table above), including feature records, which the user writes too. Documents
committed to the repository are read through the repo-context
`## Work tracking` section and never written to.
