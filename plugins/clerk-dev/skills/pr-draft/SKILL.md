---
name: pr-draft
description: Draft, refine, and post pull request descriptions, one per repository in the change. Drafts go to .clerk-dev/pr-description.md; refinements are made in place and logged as notes that later drafts follow; posting pushes the branches, creates the pull requests, and links the siblings to each other. Use whenever the user asks for a PR description in any words: "draft a PR description", "draft the PR description for this", "write the PR description", "describe this PR", "write the PR descriptions for the feature", "in the PR draft, ...", "refine the PR description", "post the PRs", "open the pull requests", or /clerk-dev:pr-draft. Do not start it unprompted, from another skill, or at the end of a build, and never post without the user asking to post.
argument-hint: "[--base <branch>] [<repo>...]"
allowed-tools:
  - Bash(git check-ignore *)
  - Bash(git diff *)
  - Bash(git for-each-ref *)
  - Bash(git grep *)
  - Bash(git log *)
  - Bash(git ls-files *)
  - Bash(git reflog show *)
  - Bash(git remote get-url *)
  - Bash(git rev-list *)
  - Bash(git rev-parse *)
  - Bash(git show *)
  - Bash(git status *)
  - Bash(git worktree list *)
  - Bash(gh pr view *)
  - Bash(python3 *)
  - Read
  - Write
  - Edit
  - Grep
  - Glob
  - Agent
---

# Pull request descriptions

When talking to the user, follow "Talking to the user" in `skills/review/tracking.md`: the feature first, the bookkeeping last or not at all, a choice opening with its situation and a worked example, and ids named: every id (DEC-x7qa, BUILD-9bz3, BL-k3f9, PASS-7qm2, F-k3f9) is said in its short form with a gloss of what it is on its first mention in each message, including in relayed subagent reports, list items, and labels; get the short form and the gloss with `records.py names`.

If this conversation was compacted, re-read this file before going on: a
compacted skill may be cut short, and the steps it drops are the ones that
keep the work safe. Prefer `/clear` at a natural boundary to compaction; the
`checkpoint` skill writes down what is pending first.

This skill writes, for each repository of a unit of work, the description a
reviewer reads first, in the shape the change calls for. It gathers and checks;
`style.md` next to this file says how the draft looks, with a worked example
per shape. Read `style.md` before writing anything and follow it.

A first draft is rarely the last. The skill has three modes, picked from what
the user asks:

- **Draft** (steps 1 to 11): write the descriptions, or write them again.
- **Refine** (step 12): change a draft as the user asks, and log each change
  as a note, so a later draft keeps it.
- **Post** (step 13): only when the user asks to post. Push the branches,
  create the pull requests, link the siblings to each other, and post each
  discussion item the user says yes to as its own comment.

The scripts below are in `${CLAUDE_PLUGIN_ROOT}/scripts/`.

## Discussion items

A discussion item is a question for the reviewers, written only when the
user asks for one, each to its own file in the directory `paths.py <worktree>
pr-discussion` prints, and is posted as its own comment on the pull request.

An item's file is named `<NN>-<slug>.md`, with `NN` two digits and the slug
lowercase letters, digits, and hyphens only, because the name goes into shell
commands and the record of posted items refuses any other. An item's number is
fixed once its file is written, because the record of posted items knows an
item by its file name, so a renumbered item would look unposted. A new item
takes the number after the highest one among the files in the directory and
the items `pr-posted.py discussion` lists, whichever is higher, so it never
takes the name of a posted item whose file was deleted.

An item that concerns one specific line or range of the diff names it in an
anchor, its file's first line: `<!-- on <path>:<line> -->`, or `<!-- on
<path>:<first line>-<last line> -->` for a range, with the path from the
repository's root and the lines numbered on the branch's side of the diff.
Such an item is posted as a review comment on that line, which opens a thread
reviewers can resolve. The anchor is chosen when the item is written, and only
when one line or range is what the question is about; an item about the
change as a whole has none and is posted as a top-level comment.

After its anchor, if it has one, an item opens with one bold question sentence
on its own line, then a paragraph of the context behind the question, and each
alternative is one paragraph. It stands alone, naming what it is about rather
than pointing at the body, since a comment is read apart from the description.

## 1. The repositories

The unit is every row of the workspace file (`paths.py <worktree> workspace`, read as
`skills/review/workspace-manifest.md` says), or only this worktree when there
is no workspace. `<repo>` arguments narrow it to those rows. A row whose
worktree is missing gets one line in the report and is skipped.

Run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/preflight.py <worktree>...` once
for all of them: branch, HEAD, remote main, merge base, commits, diff stat,
branch notes, workspace rows, open follow-ups, and the latest review run.

## 2. The base

The base is the branch the pull request merges into, per repository:

1. the user's answer or `--base`;
2. else the open pull request's base: `gh pr view <branch> -R <owner>/<repo>
   --json number,url,baseRefName,body` (owner and repo from `git -C <worktree>
   remote get-url origin`), skipped silently when `gh` is missing or finds no
   pull request. Keep its number, link, and body for later steps;
3. else the branch this one was cut from, as its reflog records it: the last
   line of `git reflog show --format=%gs <branch>` reads `branch: Created from
   <start point>` when the branch was created here, and a start point that is
   a branch other than the default is the base;
4. else the closest branch that holds its first commit. The default is the
   workspace row's `Main`, else `origin/HEAD`. Take the first commit after the
   merge base with the default (`git rev-list --first-parent --reverse <merge
   base>..HEAD`) and list the remote branches that hold it (`git for-each-ref
   --format='%(refname:short)' --contains <that commit> refs/remotes`), leaving
   out `origin/HEAD`, this branch's own remote branch, and any branch that
   contains HEAD, since it was cut from this one. Of those and the default, the
   base is the one whose merge base with HEAD has the fewest commits after it
   (`git rev-list --count <its merge base>..HEAD`); ties go to the default.
   With no default and no candidate, ask. A branch cut from this one before its
   latest commit looks the same to git as a parent that moved on, so a base
   other than the default chosen this way is named in the report as possibly
   stacked on this branch.

The base is always the remote-tracking ref (`origin/<base>`), never a local
branch; never fetch. When the ref does not exist here, say so and ask the user
to fetch it. An inferred base is used without asking and stated in one line of
the report, so a wrong guess is caught. The diff is `git diff
origin/<base>...HEAD`, from the merge base.

The branches stacked on this one are the remote branches that hold this
branch's first commit after its merge base with the base (`git rev-list
--first-parent --reverse origin/<base>..HEAD`, then `git for-each-ref
--contains` as above), less `origin/HEAD` and this branch's own remote branch,
so a branch cut before this branch's latest commit is one of them.

A repository with no commits after its base gets one line in the report and no
draft.

## 3. Gather

For each repository, read:

- the full commit messages: `git log --format='%h %s%n%b'
  origin/<base>..HEAD`;
- `git diff --stat origin/<base>...HEAD`, then the diff itself, in full (by
  the writers of step 6 when the diff is large);
- why the change exists: the branch notes' Purpose, and the feature's active
  records (`python3 ${CLAUDE_PLUGIN_ROOT}/scripts/records.py list <worktree>
  --active`, then the briefs, decisions, and designs that bear on this
  repository);
- the user's notes in `.clerk-dev/notes/` of this worktree and of the base
  branch's worktree (`git worktree list --porcelain`; the main checkout for
  a branch off main), since a stacked branch is spun up from its base and
  the incident or plan behind it is often written there. List the Markdown
  files with their first heading and read only those whose name or heading
  bears on this change, since the main checkout's notes cover every branch;
  open another file only when a note read points at it. Take what happened,
  in plain words, and never a credential, hostname, command line, or a
  customer's or person's name, because the draft is posted;
- what is open, which stays out of the draft and goes to the report (step
  10): the open items in briefs (`records.py digest <worktree>`), the open
  deferred items (`paths.py <worktree> deferred`), the worktree's open
  backlog follow-ups this branch owes (`python3
  ${CLAUDE_PLUGIN_ROOT}/scripts/backlog.py list <worktree> --owed`), and the
  latest review's deferred and discussed findings (`.clerk-dev/review.md`;
  with no report there, a review planned but not run, there are none, and the
  review warning below covers it);
- what the Description links (`style.md`): the base's pull request, when the
  base is another branch with an open pull request (`gh pr view <base> -R
  <owner>/<repo>`); the pull requests of the branches stacked on this one
  (step 2), each from `gh pr view <branch without origin/> -R <owner>/<repo>`,
  else the branch name; and the review comment or issue the change answers,
  from the commits, the records, or the user;
- the pull request's current body, when there is one, and an earlier
  `.clerk-dev/pr-description.md`, when there is one: the author's own
  statement, to build on where it still holds;
- the draft notes (`paths.py <worktree> pr-notes`, step 12), when there are
  any: every note for this repository is a rule for this draft, and every
  open note for this pull request is an edit it keeps;
- the review's state: `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/status.py
  <worktree> --focus review --no-mark`. Findings open in Fix before merging,
  or commits no review has read (no review at all included), do not stop the
  draft: they get a one-line warning in the report.

For an operational change (`style.md` Shapes), the background often lives
outside the code: the incident or rollback that forced it, and work done by
hand to make the step possible, such as a cluster scaled up. Take it from the
records, the notes, and this conversation; when none says what forced the change
or what was done outside the code, ask the user in one question before
writing, since a draft without it is rewritten around it.

Everything is translated into what the change does: nothing in the draft cites
where it came from.

When re-drafting, keep the user's edits. They are the differences between
`.clerk-dev/pr-description.md` and the generated copy (`paths.py <worktree> pr-generated`),
the copy of what the skill last wrote (step 10), together with the open notes
for this pull request. Carry each into the new draft unless the code has
changed under it, and then say so in the report. An edit or a repository note
in a section `style.md` no longer has (Left out on purpose, Gaps, sizes, a
stage's Key idea, a `## Discussion` section in the body) is not carried, and
its open items go to the report. An earlier draft's `## Discussion` section,
edited or not, is not dropped: each of its items is written to its own file in
the pr-discussion directory, as Discussion items says, and the report says which
items were moved there.

The discussion items (Discussion items above), the files in the directory `paths.py
<worktree> pr-discussion` prints, are the user's: a re-draft keeps them, and
never rewrites one whose file name `python3
${CLAUDE_PLUGIN_ROOT}/scripts/pr-posted.py discussion <worktree>` lists as
posted. An item the user asks for anew is numbered as Discussion items says.

## 4. The template

Look where GitHub does, with one call:

```
git -C <worktree> ls-files ':(icase)pull_request_template.md' ':(icase).github/pull_request_template.md' ':(icase)docs/pull_request_template.md' ':(icase)pull_request_template/*.md' ':(icase).github/pull_request_template/*.md' ':(icase)docs/pull_request_template/*.md'
```

A single `pull_request_template.md` is the template. With none, a
`PULL_REQUEST_TEMPLATE/` directory with one file is the template, and with
several, ask the user which. With no template at all, the draft has no
template sections, as `style.md` No template says. A template's headings, checkboxes, and order are kept and filled
as `style.md` says.

## 5. The shape

Before writing, choose the draft's shape from the change's kind and its parts,
as `style.md` Shapes says. The report names it (step 11), so the user can
redirect it.

For a feature or a multi-part change, list its parts, in the order
`style.md` gives under Walkthrough for a multi-part change, and assign the
diff's files to them. Then list the non-test files no part holds (`git diff
--name-only`, less the assigned ones): each goes to a part that uses it, else
to "Other files, outside any part". Do this before launching any writer, so
no shared file falls between parts. A file is test-only when its name marks it
so (it matches the `tests` row of `skills/review/routing.md`) or nothing
outside tests imports it; test-only files are assigned to no part.

## 6. Write the draft

Write the draft in its shape, as `style.md` says. A diff is large when its
non-test lines run past about 1k or it has more than three parts.

A feature or a multi-part change is written parts first, then what is
assembled from them (step 7): with a large diff, one subagent writes each
part (a few small parts may share one); otherwise write the parts yourself.
Every other shape has no parts: write it yourself, unless its diff is large.
One subagent writes a whole draft for a shape without parts whose diff is
large, and for each repository of a unit of several whose diff is not large.

Launch every subagent of the unit in one message, as `general-purpose` with
`model: opus`. Write what every writer shares (the shape, the part list with
each part's files, the terms several parts lean on with the part that
explains each, and the part that owns each request and response type) to one
brief in the scratchpad, and give each writer its path. Give each writer the
following, and follow the same yourself when you write a draft or a part:

- the worktree and `origin/<base>`;
- the shape, and for a part writer the full part list (so it knows its
  neighbors), its part, and its files;
- the shared terms its part explains, and those other parts explain, so it
  links rather than explains them again;
- the notes for this repository and the open notes for this pull request
  that bear on its part (step 12);
- the path of `style.md`, to write exactly as it says, a part writer as its
  Parts and Words say;
- these duties: read its diff in full, and write about no other file; check
  every Before cell against the base before writing it (`git show
  origin/<base>:<path>`, `git grep <pattern> origin/<base>`), and a claim
  about another service's behavior in that service's repository when it is
  checked out locally; grep the base for each term it leans on, to find the
  ones the branch coins; return a claim it cannot check instead of writing
  it; write no file.

Each returns its section, or its whole draft; for a multi-part change, its
row of the contents table (section, what changes); its open items, for the
report; the commits whose type disagrees with what they do; capabilities a
reviewer would ask "what can it do?" about, with where it put them; the claims
it left out; and the request and response fields its files add, remove, or
rename, with the routes that carry them, for the types its part owns. A field
is owned by the part whose files define its request or response type; other
parts link to it rather than describe it again.

## 7. Assemble and check

For a feature or a multi-part change, write from the parts the Other files
table, the Description with the sections that apply, and the template sections
last. The TLDR, a multi-part change's contents table, and a diagram go in only
where `style.md` says each belongs; whether a structure passes the diagram
test is judged here, after reading every part, since a writer sees only its
own. Then check that they agree: the contents table and the sections name the
same parts in the same order, and every anchor link resolves to a heading; no
section restates another (the Description lists no parts); a new route is
described only in its part; each capability reviewers would ask about has one
home. Any claim in the Description about the base is checked like the parts'
are.

Two checks, made on every draft, are written out, and their lists go in the
report (step 11):

- **Behavior changes.** The commits `skills/review/commits.md` marks live or
  breaking (sorted from the diff when untyped, and counting as live a typed
  refactor or chore a writer found to change behavior), plus, on a stacked
  base, those changing code on the base. Each is listed with the row or sentence
  that holds it, as `style.md` Parts says a change earns a Before/After row:
  a row in a part or in Client-facing changes, The fix or Improvements, a
  small change's "This PR" sentence, the Description for a change no caller
  sees, "refactor fallout, no row" for documentation text that falls out
  of a refactor, or, in the operational shape, the Rollout step that uses it
  or "supporting code, no sentence" for code that only serves the step.
- **Fields.** Each request and response field the writers returned, with the
  Client-facing row, or the new route's part, that holds it. A removed
  field's row names what replaces it.

A change or field held nowhere is given a home; a small draft that needs a
row for it takes the fix or feature shape instead (`style.md` Shapes).

## 8. Critics

The critics in the table below read every draft the Draft mode writes before the user sees it;
Refine and Post run none. A **critic** is a subagent that reads the assembled
draft with one focus and returns **proposals**, each one change: a **cut**
removes text, a **rewrite** replaces a sentence with a shorter or plainer one,
a **definition** adds one sentence after the sentence that first uses a
term, and a **shape** proposal names another shape for the whole draft. A
**round** is every critic run once on the current draft.

| Critic | Focus | Returns |
| --- | --- | --- |
| diff details | text a reviewer reads in the diff, of the kinds `style.md` Words lists under **Only what the diff does not show.** | cuts |
| newcomer | a term a newcomer would not know | a rewrite into plain words where they carry the meaning; else, for a term the branch coins, one definition |
| one home | a fact stated in more than one place (`style.md` Shapes, "Each fact has one home") | cuts of every statement but the fact's home |
| section rules | text that the `style.md` rules for its section do not allow | cuts and rewrites |
| concision | filler, a lead-in that announces, a sentence that repeats its table or example | rewrites that lose no fact |
| section weight | a section, table, or list a reviewer would not miss, judged against the change's purpose in one sentence; a shape bigger than the change needs | cuts of whole sections, tables, and lists, and a shape proposal |

Put each assembled draft in the scratchpad, since the draft file is written
only in step 10, and write what its critics share to one brief there:

- the draft's path, the path of `style.md`, the worktree and `origin/<base>`,
  the change's purpose in one sentence, and the diff stat, with which a critic opens a path of the diff when unsure;
- the user's edits and the notes step 3 carries, which no proposal may undo;
- these duties: edit nothing and write no file; propose when unsure whether
  text earns its place, since the session judges every proposal;
- the answer: one entry per proposal, or the line "No proposals." alone.

  ```
  ## <cut | rewrite | definition | shape>, <critic>

  - Section: <the draft heading the text sits under>
  - Was: <the text exactly as the draft has it, in full>
  - Now: <the replacement; "removed" for a cut>
  - Why: <the reason>
  - Rule: <the style.md section and the rule's bold lead, or its first words when it has none; or "none">
  ```

  For a definition, Was is the sentence that first uses the term, and Now is
  that sentence followed by the definition. For a shape proposal, Section is
  "whole draft", Was is the draft's shape, and Now is the shape proposed, both
  as `style.md` Shapes names them.

Launch every critic of the unit in one message, each critic once per draft, as
`general-purpose` with `model: opus`, each with the brief's path and its
focus; no critic reads another's proposals.

Apply each proposal that holds and reject the rest, each with a reason. A cut
holds when the diff or another section of the draft carries what it removes,
or a `style.md` rule backs it; a diff-details cut holds unless the text it
removes states a deploy prerequisite or a risk, and a setting's reason is
neither. A rewrite holds when it loses no fact, and a definition only for a term the
branch coins that no plain rewrite can replace; either is rejected when a term,
figure, or claim its Was does not carry fails the check against the diff or
the base that a writer's claim gets (step 6). A proposal that would undo a user's edit or a note step 3
carries is rejected. A shape proposal is judged before the round's other
proposals and only in the first round, and Was names a shape, not text, so the
word-for-word rule below does not apply to it. It holds when `style.md` Shapes
backs the new shape; then the draft is rewritten in that shape, the round's
other proposals are rejected for that reason, and the second round runs on
the rewritten draft. When two proposals touch the same text, a cut wins over
a rewrite, and of two rewrites, the plainer one that loses no fact is applied
and the other is rejected for that reason. A proposal whose Was is not word for word in the draft the
round's critics read is rejected, since applying it would mean guessing which
text the critic meant. Read the entries out of each answer, ignoring text and
fences around them; an entry missing a field is rejected on its own. A critic
whose answer holds no readable entry and no "No proposals." line is launched
once more, told what was wrong; when that answer fails too, the round goes on
without it.

A second round runs on the edited draft only when the first round's applied
proposals changed it, with the first round's rejected proposals and their
reasons added to the brief so no critic returns them again; a proposal
rejected for a Was that did not match is left off that list, so its critic may
quote the text again. No third round
runs. After the last round, run the checks of step 7 again on the edited draft
and put back whatever they need; a proposal a check undoes counts as rejected.

The critics run before the pass over several drafts (step 9), because that
pass puts shared terms and the deploy order in the same words in every draft,
and a critic would reword one draft's copy.

## 9. Several repositories

Draft each repository in its own worktree with its own base, then make one
pass over all the drafts:

- each names its sibling pull requests as a bullet list, one per repository,
  with what each holds: number and link when `gh pr view` finds one in that
  worktree, else the branch name;
- each defines the terms it shares with its siblings in the same words;
- each deployment section states the deploy order and what depends on what,
  in the same words in every description. The order comes from the records
  and follow-ups that state a contract dependency; when none does, ask;
- the same thing has the same name in every draft.

Drafts name siblings by branch. Posting (step 13) replaces each with its pull
request's number and link.

## 10. Write the file

Write each draft to `<worktree>/.clerk-dev/pr-description.md`, replacing an
earlier one, as plain Markdown with no hard wrapping and no render step, and
the same text to the path `paths.py <worktree> pr-generated` prints, the
record of what the skill wrote, against which step 3 finds the user's edits.
First run `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/paths.py ensure <worktree>`,
which creates `.clerk-dev/` and excludes it from git; say so once when it had to.

When the user asked for discussion items, write each to its own file as
Discussion items says. Nothing else about the draft changes: the body holds no
discussion section.

Write every proposal of step 8 to the path `paths.py <worktree> pr-proposals`
prints, replacing an earlier file, also when no proposal was made. The file is
kept for calibrating the critics later, and no step reads it. Under a
`# Critic proposals` title it holds `## Applied`, then `## Rejected`, each entry
as its critic returned it, its heading numbered from 1 across both rounds
(`## 3. cut, one home`), and a rejected entry ending in
`- Rejected because: <the reason>`. A last `## Left out` section names each
critic left out of a round, with the round and why.

Drafting and refining use only `gh pr view`, and never preview the draft:
the user previews it with their own tools. Only step 13 creates or edits a
pull request.

## 11. Report

After writing the draft, show the lifecycle strip (`skills/review/tracking.md`).

Per repository, in a few lines:

- the draft's absolute path and its title;
- the base, in one line ("Base: origin/master, the default branch");
- the shape, in one line, with the parts for a feature or a multi-part change
  ("Shape: multi-part, four parts: Scenario input, Turns that continue, Voice
  call runtime, Grading and results"), so the user can redirect it; for a
  multi-part change whose parts would split well into stacked pull requests
  (each mergeable on its own, in order), say so in one more line, since
  shorter pull requests are easier to review;
- a diagram that passes the test in `style.md` but was left out because it
  might not help, offered in one line;
- the claims that could not be checked and the sections that could not be
  filled, if any;
- the warning from step 3, if any, in one line;
- when the template has a Testing section, the Testing question: how a
  reviewer can test the change by hand, since the draft leaves Testing empty
  until the user says;
- the two checks of step 7, as lists, with what was added to make them hold;
- the user's edits and open notes carried over, and any that no longer fit
  the code;
- the discussion files, each by its absolute path, marked not posted yet, or
  posted (`pr-posted.py discussion <worktree>`) with its comment's link and
  whether it went on a line (a link ending in `#discussion_r<id>`) or as a
  top-level comment.

Then list the open items step 3 gathered and the writers returned, each
once. Keep what a reviewer would weigh before merging: known bugs, undecided
design, and gaps (what the change does not cover yet). A bug is kept only
when a reviewer could hit it by using the feature. Leave out process items
(where the branch lands, review order), internal cleanup nits, import and
module layout, items another repository has since fixed or the records have
since settled, and bugs in code the change does not touch unless the change
leans on it; a decided choice may still be described in the part it shaped,
but not as open. The follow-ups this branch owes and the deferred items are
listed by id as already tracked, and never offered again. Offer the rest, one
line each, as backlog follow-ups, and file the ones the user picks with
`python3 ${CLAUDE_PLUGIN_ROOT}/scripts/backlog.py add <worktree> "<the item>"
--kind followup --scope <its branch> --origin "<repo> <sha>"`: `<repo>` is the
repository whose code has the item, `<sha>` its HEAD (`git -C <its worktree>
rev-parse --short HEAD`), and `<its branch>` its branch, with `--repo <repo>`
added when it is not `<worktree>`'s repository.

Then the rows skipped, one line each, and the next step: refine the draft, or
ask to post the pull requests, which also links them to each other. When step
3's review state has commits no review has read, or findings open in Fix before
merging, the next step is the review or the triage, and posting comes after it.
No id is left bare.

## 12. Refine

When the user asks for a change to a draft ("in the PR draft, define pin
earlier", "drop that section"), make it in `.clerk-dev/pr-description.md` of
the repositories it concerns, and in their siblings when the change is to
something every draft shares (a shared term, the deploy order). Then log it in
the draft notes of each repository changed (`paths.py <worktree> pr-notes`), one entry per
change:

```
## N. <what changed, in a few words>

- Scope: pr | repo | plugin
- Change: <what was changed, before and after in short>
- Why: <the user's reason, in their words where they gave one>
- Rule: <the rule it suggests, for repo and plugin scope>
- Status: open | folded | dropped
```

The scope says where the change applies, proposed by the skill in one line
for the user to correct. A change that contradicts or goes beyond `style.md`
is proposed as plugin, not repo, since a rule the style lacks would help any
team:

- **pr**: this pull request only; a later draft keeps the edit, and no rule
  is drawn.
- **repo**: a rule for every draft in this repository ("this repository's
  Testing section is left empty"). It stays open, and every later draft here
  follows it.
- **plugin**: a rule that would help any team. It is followed here like a
  repo note, and is open for whoever maintains the plugin to fold into
  `style.md`; mark it folded once they have.

A note whose change a re-draft can no longer carry (the code moved) is marked
dropped, with why. A change the user makes by hand needs no note: step 3
finds it by comparing the files.

A change to a discussion item is made in its file. An item already posted
(`pr-posted.py discussion <worktree>`) is not posted again: the report says its file now
differs from the comment, with the comment's link.

## 13. Post

Only when the user asks to post ("post the PRs", "open the pull requests"),
for every repository of the unit that has a draft. Every path and file name
put into a command of this step is in single quotes, since the shell would
split or expand one holding a space or a `$`.

1. **Ask how to post**, unless the request said: as draft pull requests or
   ready for review, the same for all of them unless the user splits them.
   Also name each discussion item not yet posted (its file name not in
   `pr-posted.py discussion '<worktree>'`) and ask whether to post it,
   unless the request said; an item is posted only on the user's yes, as for
   any write others see. When the branch already has an open pull request
   (step 2 kept its number and link), first record it as **Create** says, and
   bring the record of posted items in line with GitHub, so an item that an
   interrupted or failed Post put up is recorded and not offered again: pipe
   each of `gh pr view <number> -R <owner>/<repo> --json comments` and `gh api
   --paginate repos/<owner>/<repo>/pulls/<number>/comments` into `python3
   ${CLAUDE_PLUGIN_ROOT}/scripts/pr-posted.py reconcile-discussion
   '<worktree>'`, which records each item whose marker (**Comment**) it
   finds. When either listing fails, post no discussion item and say why. A
   pull request this Post creates has no comments yet, so there is nothing to
   bring in line.
2. **Push.** For each branch with no remote branch, or with commits its remote
   branch lacks: `git -C '<worktree>' push -u origin <branch>`, never with
   force. If any push is rejected, stop before creating any pull request, and
   say which branch and why.
3. **Create.** For each repository with no open pull request for the branch
   (`gh pr view`): the title is the draft's Title section; the body is
   everything after it, written to the path `paths.py '<worktree>' pr-body` prints (`<pr-body>`) with soft wraps
   joined: an editor or formatter may have hard-wrapped the draft, and GitHub
   shows every newline in a body as a line break. Join each paragraph's and
   each list item's continuation lines into one line, and leave code blocks,
   tables, headings, and `<details>` tags as they are. Run `gh pr create
   -R <owner>/<repo> --base <base> --head <branch> --title "<title>"
   --body-file '<pr-body>'`, adding `--draft` for a
   draft. Owner and repo come from `git -C '<worktree>' remote get-url origin`,
   without the host, any leading `/` or `:`, and a trailing `.git`. A
   repository that already has an open pull request keeps its body; only step
   4 touches it.
   Record each pull request created, or found open, with `python3
   ${CLAUDE_PLUGIN_ROOT}/scripts/pr-posted.py record '<worktree>' --number <number>
   --url <url>`, so the lifecycle strip can say it was posted.
4. **Link.** Once every pull request exists, for each one: read its body with
   `gh pr view --json body`, since the user may have edited it on GitHub;
   replace each sibling's branch name in the sibling list with its number and
   link (`[#123](<url>)`), changing nothing else; and save it with `gh pr edit
   <number> -R <owner>/<repo> --body-file '<pr-body>'`.
   Write the same body back to `.clerk-dev/pr-description.md`, under its
   Title section, and to the generated copy.
5. **Comment.** For each discussion item the user said yes to, in file name
   order, write the comment's body to `<pr-body>`: the item's marker line,
   `<!-- clerk-dev discussion: <file name> -->`, by which **Ask how to post**
   and the review's import of pull request comments find it, then a blank
   line, then the item's text without its anchor line, with soft wraps joined
   as **Create** joins the body's. Then post it:
   - An item with an anchor (Discussion items) goes on its line as a review
     comment: `gh api repos/<owner>/<repo>/pulls/<number>/comments -F
     body=@'<pr-body>' -f commit_id=<head sha> -f path='<path>' -F
     line=<last line> -f side=RIGHT --jq .html_url`, adding `-F
     start_line=<first line> -f start_side=RIGHT` for a range, with `<head
     sha>` from `gh pr view <number> -R <owner>/<repo> --json headRefOid --jq
     .headRefOid`; it prints the comment's link. For a single line, the last
     line is that line. When GitHub refuses the line with HTTP 422 because it
     is not part of the diff, nothing was posted, so post the item as a
     top-level comment instead, as below.
   - Any other item goes up as a top-level comment: `gh pr comment <number>
     -R <owner>/<repo> --body-file '<pr-body>'`, which prints the comment's
     link.

   Then record it with `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pr-posted.py
   record-discussion '<worktree>' --item '<file name>' --url <link>`. When a
   comment fails, post none of the remaining ones and say which failed and
   why.
6. **Report**: first show the lifecycle strip (`skills/review/tracking.md`). Then each pull request's number, link, and whether it is a draft;
   each discussion item posted, with its file name, its link, and whether it
   went on a line (its path and lines) or as a top-level comment, naming an
   item posted as a top-level comment because GitHub refused its line; and
   any repository or item not posted with why. A single repository has no
   sibling list, and step 4 is skipped.
