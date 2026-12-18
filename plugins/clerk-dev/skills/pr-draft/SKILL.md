---
name: pr-draft
description: Draft, refine, and post pull request descriptions, one per repository in the change. A draft starts at its smallest true form, with every other section a numbered held-back item the user adds. Drafts go to .clerk-dev/pr-description.md; refinements are made in place and logged as notes that later drafts follow; posting pushes the branches, creates the pull requests, and links the siblings to each other. Use whenever the user asks for a PR description in any words: "draft a PR description", "draft the PR description for this", "write the PR description", "describe this PR", "write the PR descriptions for the feature", "in the PR draft, ...", "refine the PR description", "add 2 and 4 to the PR draft", "add held-back items 2 and 4", "post the PRs", "open the pull requests", or /clerk-dev:pr-draft. Do not start it unprompted, from another skill, or at the end of a build, and never post without the user asking to post.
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
reviewer reads first, starting at its smallest draft, and a **held-back list**:
the numbered list of opt-in sections and facts the draft leaves out, kept in
one file per worktree and shown in the report, from which the user adds what
they want. It gathers and checks; `style.md` next to this file defines the
smallest draft, the opt-in sections, and the reviewer-question test, and says
how a draft looks. Read `style.md` before writing anything and follow it.

A first draft is rarely the last. The skill has three modes, picked from what
the user asks:

- **Draft** (steps 1 to 11): write the smallest drafts and their held-back
  lists, or write them again.
- **Refine** (step 12): add held-back items, or change a draft as the user
  asks, and log each change as a note, so a later draft keeps it.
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

The items are the user's: a re-draft keeps them, and never rewrites one whose
file name `python3 ${CLAUDE_PLUGIN_ROOT}/scripts/pr-posted.py discussion
<worktree>` lists as posted. A change to an item is made in its file, and an
item already posted is not posted again: the report says its file now differs
from the comment, with the comment's link.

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
3. else the branch the worktree is stacked on: when `python3
   ${CLAUDE_PLUGIN_ROOT}/scripts/records.py base <worktree>` prints a branch on
   its `stacked on:` line, the base is `origin/<that branch>`. Read it even when
   an open pull request gave the base, and when the two differ, say so in one
   line in the report;
4. else the branch this one was cut from, as its reflog records it: the last
   line of `git reflog show --format=%gs <branch>` reads `branch: Created from
   <start point>` when the branch was created here, and a start point that is
   a branch other than the default is the base;
5. else the closest branch that holds its first commit. The default is the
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
- `git diff --stat origin/<base>...HEAD`, then the diff itself, in full
  unless it is large, past about 1k non-test lines; of a large diff, the files
  the deploy facts, the checks of step 7, and the opening sentences need;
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
  11): the open items in briefs (`records.py digest <worktree>`), the open
  deferred items (`paths.py <worktree> deferred`), the worktree's open
  backlog follow-ups this branch owes (`python3
  ${CLAUDE_PLUGIN_ROOT}/scripts/backlog.py list <worktree> --owed`), and the
  latest review's deferred and discussed findings (`.clerk-dev/review.md`;
  with no report there, a review planned but not run, there are none, and the
  review warning below covers it);
- the links of the smallest draft (`style.md` The smallest draft): the base's
  pull request, when the base is another branch with an open pull request
  (`gh pr view <base> -R <owner>/<repo>`); the pull requests of the branches stacked on this one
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

For an operational change (`style.md` Rollout), the background often lives
outside the code: the incident or rollback that forced it, and work done by
hand to make the step possible, such as a cluster scaled up. Take it from the
records, the notes, and this conversation; when none says what forced the change
or what was done outside the code, ask the user in one question before
writing, since a draft without it is rewritten around it. What forced it is one
of the opening sentences, and the work done outside the code is a Rollout
step.

Everything is translated into what the change does: nothing in the draft cites
where it came from.

When re-drafting, keep the user's edits. They are the differences between
`.clerk-dev/pr-description.md` and the generated copy (`paths.py <worktree> pr-generated`),
the copy of what the skill last wrote (step 10), together with the open notes
for this pull request. Carry each into the new draft unless the code has
changed under it, and then say so in the report. A re-draft keeps in the draft
every opt-in section a note added or the user edited, and leaves off the
held-back list every item an open note records the user removing. An edit or a
repository note in a section `style.md` no longer has (Left out on purpose,
Gaps, sizes, a stage's Key idea, The problem, The fix, Improvements, "This PR"
bullets) is not carried, and
its open items go to the report. An earlier draft's `## Discussion` section,
edited or not, is not dropped: each of its items is written to its own file in
the pr-discussion directory, as Discussion items says, and the report says which
items were moved there.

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

## 5. What joins the draft

Before writing, apply the Rollout and The cause rules of `style.md`, which
say when each joins the smallest draft. Every other opt-in section the change
has material for becomes a held-back item, a diagram that passes the test in
`style.md` included, and so does a fact the reviewer-question test keeps out
of the draft but some reviewer could still ask about. Each item gets the
fields step 10 writes, and the items are numbered from 1 in each repository.

## 6. Write the draft

Steps 5 to 7 launch no subagent: write each smallest draft yourself, as
`style.md` says, also for a large diff and in a unit of several repositories,
following the notes step 3 carries. Check every claim about the base against
the base before writing it (`git show origin/<base>:<path>`, `git grep
<pattern> origin/<base>`), and a claim about another service's behavior in
that service's repository when it is checked out locally. Grep the base for
each term the draft leans on, to find the ones the branch coins. Leave out a
claim you cannot check, and report it.

## 7. Check

Two checks are made on every draft:

- **Behavior changes.** The commits `skills/review/commits.md` marks live or
  breaking (sorted from the diff when untyped, and counting as live a typed
  refactor or chore that changes behavior), plus, on a stacked base, those
  changing code on the base.
- **Fields.** Each request and response field the diff adds, removes, or
  renames, with the routes that carry it.

Each change and field gets one place: a sentence of the draft, a deploy fact,
a held-back item, or one of two labels that need no text, "supporting code"
for code that only serves a Rollout step and "refactor fallout" for
documentation text that falls out of a refactor. A break callers see is a
sentence of the draft, as `style.md` The smallest draft says.

## 8. The cutting reviewer

The **cutting reviewer** is one subagent that reads a first draft once and
proposes cuts and rewrites: a **cut** removes text, and a **rewrite** turns a
sentence that states a mechanism into one that states the outcome, and does
nothing else. The Draft mode launches one per draft, for one round; Refine
and Post launch none.

Put each draft in the scratchpad, since the draft file is written only in
step 10, and write its reviewer's brief there:

- the draft's path, the path of `style.md`, the worktree and `origin/<base>`,
  the change's purpose in one sentence, and the diff stat, with which the
  reviewer opens a path of the diff when unsure;
- the protected text, which no proposal may remove or undo: each deploy fact,
  risk a deployer watches, break callers see, and link of the smallest draft,
  and the user's edits and the notes' changes step 3 carries;
- these duties: judge text by the reviewer-question test; edit nothing and
  write no file; propose when unsure, since the session judges every
  proposal;
- the answer: one entry per proposal, or the line "No proposals." alone.

  ```
  ## <cut | rewrite>

  - Section: <the draft heading the text sits under>
  - Was: <the text exactly as the draft has it, in full>
  - Now: <the replacement; "removed" for a cut>
  - Why: <for a cut, the question no reviewer would ask; for a rewrite, the mechanism it replaces>
  ```

Launch the unit's reviewers in one message, as `general-purpose` with
`model: opus`, each with its brief's path.

Read the entries out of each answer, ignoring text and fences around them; an
entry missing a field is rejected on its own. A proposal whose Was is not word
for word in the draft is rejected, since applying it would mean guessing which
text the reviewer meant, and so is one that would remove or undo protected
text. A cut holds when its text fails the reviewer-question test. A rewrite
holds when it only turns a mechanism into an outcome, loses no fact, and adds
no term, figure, or claim that fails the check of step 6. When a cut and a rewrite touch the same text, the cut
wins. An applied cut's text goes to the held-back list when some reviewer
could still ask its question, and is dropped
otherwise. An answer with no readable entry and no "No proposals." line is
asked for once more, told what was wrong; when that answer fails too, the
draft goes on without it. After the round, run the checks of step 7 again and
put back what they need; a proposal a check undoes counts as rejected.

This step runs before step 9, because that pass puts the deploy order in the
same words in every draft, and the reviewer would reword one draft's copy.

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

Write the held-back list to the path `paths.py <worktree> pr-held-back`
prints, replacing an earlier file, also when the list is empty, because a stale
list would answer "add 2" with the wrong section. An empty list is the title
alone:

```
# Held back

## 1. The cause

- Answers: why did an update lose its `fields` value?
- Holds: the default replica identity leaves an unchanged TOASTed value out of the change record
- From: the Postgres migration; the clickhouse-sync changelog writer
- Status: held
```

The heading holds the item's number and the section it would become; Answers,
the reviewer's question; Holds, what the section would say, in one line; From,
the diff paths or commits it draws on, so step 12 can write it after `/clear`;
and Status, `held`, or `added` once step 12 wrote it. An item the cutting
reviewer cut carries that text in full in a fenced block after its fields.

Write every proposal of step 8 to the path `paths.py <worktree> pr-proposals`
prints, replacing an earlier file, also when no proposal was made. The file is
kept for calibrating the cutting reviewer, and no step reads it. Under a
`# Cutting reviewer proposals` title it holds `## Applied`, then `## Rejected`,
each entry as returned with its heading numbered from 1 (`## 3. cut`). An
applied cut ends in `- Outcome: held as <number>` or `- Outcome: dropped`, and
a rejected entry in `- Rejected because: <the reason>`. When no answer could
be read, the file holds the title and the line "No readable answer."

Drafting and refining use only `gh pr view`, and never preview the draft:
the user previews it with their own tools. Only step 13 creates or edits a
pull request.

## 11. Report

After writing the draft, show the lifecycle strip (`skills/review/tracking.md`).

Per repository, in a few lines:

- the draft's absolute path and its title;
- the base, in one line ("Base: origin/master, the default branch");
- the held-back list, one numbered line per item naming the section it
  would become and what it would say ("1. The cause: the default replica
  identity leaves an unchanged TOASTed value out of the change record"), then
  one line on adding items ("add 2 and 4" adds those two), naming the
  repository in a unit of several, since each list is numbered from 1;
- for a change whose parts would split well into stacked pull requests (each
  mergeable on its own, in order), one line saying so, since shorter pull
  requests are easier to review;
- each break callers see, with its sentence;
- the claims that could not be checked and the sections that could not be
  filled, if any;
- the warning from step 3, if any, in one line;
- when the template has a Testing section, the Testing question: how a
  reviewer can test the change by hand, since the draft leaves Testing empty
  until the user says;
- the user's edits and open notes carried over, and any that no longer fit
  the code;
- the discussion files, each by its absolute path, marked not posted yet, or
  posted (`pr-posted.py discussion <worktree>`) with its comment's link and
  whether it went on a line (a link ending in `#discussion_r<id>`) or as a
  top-level comment.

Then list the open items step 3 gathered, each once. Keep what a reviewer
would weigh before merging: known bugs, undecided design, and gaps (what the change does not cover yet). A bug is kept only
when a reviewer could hit it by using the feature. Leave out process items
(where the branch lands, review order), internal cleanup nits, import and
module layout, items another repository has since fixed or the records have
since settled, and bugs in code the change does not touch unless the change
leans on it; a decided choice may still be described in the draft, but not
as open. The follow-ups this branch owes and the deferred items are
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

To add held-back items ("add 2 and 4"), read the held-back list file
(`paths.py <worktree> pr-held-back`) of the repository the user names, and
ask which repository when a number fits more than one list of the unit. A
number the file lacks is not guessed: print the list. Write each named item
into the draft as its `style.md` rule says, or as plain prose under the Words
rules when `style.md` has no rule for its section, from its fenced text when it has one
and else from its From; set its Status to `added`; and log one note per item,
as below, with pr proposed as its scope. Item numbers do not change until the
next Draft.

Part writers launch only in this step, only for part sections, and only when
the diff is large (step 3). Before launching them, list the parts and assign
the diff's non-test files to them, so no shared file falls between parts; a file is
test-only when it matches the `tests` row of `skills/review/routing.md` or
nothing outside tests imports it. Launch one writer per part (a few small
parts may share one) in one message, as `general-purpose` with `model: opus`,
with one brief in the scratchpad naming every part with its files, each term
several parts lean on with the part that explains it, the notes that bear on
the parts, and the path of `style.md`. Each writer reads its files' diff in
full, writes about no other file, checks its claims as step 6 does, writes no
file, and answers with three headings, `## Section`, `## Contents row`, and
`## Left out`, the last holding "none" when it left out no claim; a writer
of several parts repeats the three headings once per part. An answer missing
the section of any part it was given is asked for once more, told what was wrong; when that
answer fails too, write that part yourself. With a diff that is not large,
write the parts yourself. Either way,
check that a contents table names the parts in their sections' order and that
every anchor link resolves to a heading.

When the user asks for any other change to a draft ("in the PR draft, define
pin earlier", "drop that section"), make it in `.clerk-dev/pr-description.md` of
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
   tables, headings, and `<details>` tags as they are. Then run `python3
   ${CLAUDE_PLUGIN_ROOT}/scripts/pr-posted.py sign-body '<worktree>'`, which
   ends the body with the line saying clerk-dev assisted the description, as
   commits and posted reviews say it, replacing any such line already there.
   Run `gh pr create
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
