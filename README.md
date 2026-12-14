# Clerk dev plugins

A Claude Code plugin marketplace with Clerk AI's development plugins.

| Plugin                  | What it does                                                                                                         |
| ----------------------- | -------------------------------------------------------------------------------------------------------------------- |
| [Clerk dev](#clerk-dev) | A feature's design records, design checks, focused writing passes, and multi-focus code review, across repositories |

## Getting started

You need access to the `clerkchat/claude-dev-plugins` repository on GitHub;
Claude Code uses your existing git credentials (SSH key or `gh auth login`). Add
the marketplace once:

```
/plugin marketplace add clerkchat/claude-dev-plugins
```

Then install the plugins you want, as each section below shows, or run `/plugin`
to browse them. Plugins are active as soon as they are installed; no restart is
needed. Updates arrive in the background, and `/reload-plugins` picks them up in
a running session.

From a shell, the same steps are:

```
claude plugin marketplace add clerkchat/claude-dev-plugins
claude plugin install <plugin>@clerk-dev
```

## Plugins

### Clerk dev

Help through the whole life of a feature: keeping its design thinking as
records, checking a design before the code exists, writing the code in focused
passes, and reviewing it. The same set of focuses (security, tenant isolation,
rollout, edge cases, and the rest) drives all four: as questions about a
design, as what to do while writing, and as what to check in a review.

The review reads your branch the way a senior reviewer would and gives you a
report to work through. It can cover a feature that spans several repositories,
and keeps track of the work one repository owes another. The review is the most
mature part; the design records, design checks, and passes are a first draft,
being refined on real features.

```
/plugin install clerk-dev@clerk-dev
```

It needs `git` and `python3`. The GitHub CLI (`gh`) is optional: when it is
installed and signed in, reviews also read the pull request's description and
its review comments.

#### The cycle

You work through a feature in a conversation, in your branch's worktree. Say
what you want in plain words; it does the legwork and asks you only for the
decisions that are yours. Join at any step: a small fix can go straight to
building, a big feature starts by thinking out loud.

| Step                 | You say                        | What happens                                                  |
| -------------------- | ------------------------------ | ------------------------------------------------------------- |
| 1. Think it through  | "let's brainstorm X"           | You talk; settled points are written down with their reasons |
| 2. Poke holes        | "check the design"             | It asks what a security or rollout reviewer would; you answer |
| 3. Build             | "build the plan"               | Small commits with tests run; it asks when a choice is open   |
| 4. Harden            | "do an edge-cases pass"        | One concern at a time, each with its own short check          |
| 5. Review            | "review the branch"            | A report; you mark each finding, it fixes what you marked     |
| 6. Wrap up           | "do a final review pass"       | Only what would hold the merge; pass or not pass              |
| 7. Describe          | "draft the PR description"     | A description per repository, shaped to the change, to post   |

At any step:

| You say             | What happens                                                                                                                                                                  |
| ------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| "where are we?"     | What is done, and what to say next                                                                                                                                            |
| "help me decide"    | The options for one choice, weighed, with a recommendation                                                                                                                    |
| "checkpoint"        | Saves what the conversation settled, so you can `/clear` safely                                                                                                               |
| "spin up"           | Takes up one or more backlog items (at most one an idea) in a new worktree off main, ready to start                                                                           |
| "grab the PR comments" | Brings the reviewers' comments into the latest review, to fix like findings                                                                                                    |
| "set up the config" | Writes `~/.claude/clerk-dev/local.md`, which the plugin needs: your repositories and their Names, worktree path pattern, and after-create command, which spin-up and filing into other repositories use |

Nothing is pushed and no pull request is opened for you.

#### How skilled engineers work, and how it helps

Iterations improve iterations: each round leaves the next one sharper. The
plugin is built around the habits that make that happen.

- **One thing at a time.** Get it working, then go over it once per concern
  (edge cases, error handling, logging, security) until it is ready for review.
  The plugin suggests which concerns the code needs and runs them in order.
- **Small loops inside big ones.** Each piece of code gets a quick look as it is
  written, each pass a check of its concern, the branch a full review, the merge
  a final one. Problems are caught in the smallest loop that can see them.
- **Seeing the pattern, not just the lines.** Reviewing or writing a change, you
  see the lines being added, not the duplication building up across them or the
  abstraction trying to emerge. Coming back to the same code in several rounds,
  the plugin looks past the new lines and says when to pull the shared shape out.
- **Guidance over triage.** Early on you decide finding by finding. Later you
  state rules ("from now on, log with the tenant id"), and every later step
  follows them. The questions that reach you get fewer and better aimed.
- **Weighing options, deliberately.** A hard choice is laid out: what is
  settled, what matters most here, each option in its smallest form, the facts
  checked, a recommendation, and what would flip it. Deciding becomes a skill
  you can see and improve.
- **Bold with new code, careful with live code.** New code is changed freely;
  live code minimally, with the rollout spelled out (see below).
- **Decisions keep their reasons.** A change of mind is a new record, not an
  edit, so months later "why polling?" still has an answer.
- **Clean up first, then build.** Reuse what exists, keep one source of truth,
  tidy the code before adding to it.
- **Saying "not now" on purpose.** Good ideas for later are parked with why and
  when to look again; work another repository owes becomes a follow-up in that
  repository's backlog, which every worktree of it shares.
- **Knowing when to stop.** The final review raises only what would hold the
  merge and does not reopen what you decided.

Choices nobody has made come back to you instead of being guessed, and
everything is kept in files, so you can stop mid-feature and pick up days later
with "where are we?".

#### Feature records

> Start a feature for report exports.
>
> Let's brainstorm how the export status gets to the browser.
>
> Capture this. / Park that idea. / What did we decide about polling?

- A feature keeps its thinking as records, each id naming its type
  (STORM-k3f9, DESIGN-m2xq, DEC-x7qa, ...): brainstorms, designs, decisions, pieces
  (the design cut into units of work), plans, and briefs (one per piece, for
  whoever builds it).
- Records are history. Each says what was true on its date; a change of mind is
  a new record that supersedes the old one.
- On a bigger feature, records carry an area (`auth`, `delivery`), named as the
  thinking splits rather than planned up front.
- Parked ideas carry why they are worth having and when to look again, until
  they are adopted or dropped. They live in the backlog of the hub (the
  repository you started the feature in), outside any worktree, so they outlive
  the branch. Spin-up takes a parked idea up in a new worktree off main, with
  the idea as the new feature's first brainstorm.
- Records live in the worktree you started in (the hub), where other
  repositories of the feature find them; `.clerk-dev/feature.md` there reads
  every active record in one file. Reviews check the code against the active
  briefs.

#### Design checks

> Check the design. / Poke holes in this. / Go through the design questions.
>
> Survey this module. / What should we refactor first in src/export?

Runs the focuses that fit what a design, plan, or brief describes (a
tenant-facing endpoint gets tenant isolation; a prompt gets the LLM focus) and
writes the questions worth settling before building, marked settle-first,
worth settling, or note. Going through them records each answer as a decision.
The design focus includes "Types that match the value": it asks whether the
design adds an optional field that only some code paths fill, a signature whose
result shape varies with an argument, or a partial load typed as the full type.

Before a change is defined, a survey reads the existing code (paths, a module,
or the code a record names) with the refactor focuses and the trap focuses that
fit it, and lists the refactors worth doing first and the traps already there.
Going through it turns each item into a constraint the next design or brief
cites, a parked idea, a fix made now, or a drop.

#### Guidance

> As a rule, every new endpoint logs the tenant id.
>
> From now on, we don't retry webhooks.
>
> What guidance have I given?

- An answer that holds beyond the case at hand is kept as a guidance record at
  one of three scopes: this branch, the feature (or one of its areas), or the
  repository. Write one by hand with
  `records.py new <worktree> guidance "<rule>" --scope branch|feature|repo`.
- When two scopes disagree, the narrower one holds: a branch rule beats a
  feature rule, which beats a repository rule.
- Every later step follows it: design checks, building, passes, and review.
  They read one generated file, written by `guidance.py <worktree>`, that lists
  the branch's Purpose and the rules of all three scopes.
- It picks up rules from your answers without being told, and says in one line
  what it recorded.
- `branch-notes.md` holds only the Role line and the Purpose; it holds no rules.

#### Raised edge cases

> Do the webhook handlers retry on a timeout?

An edge case is settled in this order, by a builder and by the edge-cases,
error-handling, and concurrency lenses alike:

1. A handoff, a brief requirement, or your decision that names how to handle
   the case is followed, and nothing is raised.
2. Otherwise a guidance rule that covers it is followed.
3. Otherwise the sibling code decides: the other handlers or importers of the
   same kind. When most of them handle the case, so does the new code.
4. When most siblings leave it unhandled, or they are split, the case is
   raised and not handled. A builder reports it on its `edge cases raised:`
   line, and a lens writes a fix that starts "Discuss first:", each with how many
   siblings go which way.

Raised cases are put to you as one list at the end of each milestone. Each
ruling is recorded as a repository rule, so the next change meets the same case
already settled.

#### Your role in a branch

`branch-notes.md` starts with a Role line, `author` when you write the branch
and `reviewer` when you review someone else's. It is inferred once, from the
branch's commits and pull request, and shown to you in one line; edit it, or
read and set it with `records.py role <worktree>`. While it is unset, the
plugin acts as for a reviewer.

| | Author | Reviewer |
| --- | --- | --- |
| A milestone's passes, pass reviews, and fixes | Run to completion | Pause for the user |
| An offered refactor | Made, as its own commit | Not made unasked |
| Suggested marks on findings | Fix, Discuss, Defer, Ignore | Post, Ignore |
| Subsumption review verdicts | Built without asking | Inventory shown, picked verdicts built |

Posting to GitHub waits for your yes in both roles.

#### Weighing options

> Help me decide how the export status reaches the browser.
>
> Weigh the options for F-k3f9.

You get:

1. What is already decided.
2. The questions that would change the answer: is the code new or live, on a
   hot path, in this branch's scope, shared with another repository.
3. What matters most, given those answers.
4. Each option in its smallest form.
5. The facts it checked in the code.
6. A ranking, a recommendation, and what would flip it.

It also starts on its own when a design question, a review discussion, or a
piece being built needs a real choice. Your pick is recorded as a decision.

#### New code and live code

Each branch says which code is which, and building, fixes, reviews, and
weighing options all follow it:

| Code                                   | How it is changed                                                                     |
| -------------------------------------- | ------------------------------------------------------------------------------------- |
| New in this branch                     | Freely: no compatibility shims or follow-up migrations, since nothing depends on it |
| Deployed code the branch means to change | Minimally, with the rollout spelled out: old and new side by side, jobs in flight, existing data |
| Other deployed code                    | Not touched; proposed to you first                                                    |

So reviews don't ask for backward compatibility in code that has never shipped,
and the same choice can rightly come out differently on a live path.

#### Building

> Build the next step of the plan.

You read the result as small commits, each with its tests run. When the work
reaches a choice no record settles, it stops and asks you rather than guessing.

Defenses are kept in proportion to the failures they handle. When a step can be
rerun without repeating an effect (a message sent, money charged), a failure is
handled by making the rerun converge to the state an unbroken run leaves, and
the one convergence test replaces a guard and a test per failure. A step that
is not safe to rerun keeps its defense, with the effect as the reason.

At the end of each milestone a subsumption review lists the defenses the
milestone added and proposes removing those a later change made redundant,
together with the tests that pin only them. `build.py range <worktree> <milestone>`
prints the milestone's commits, and `build.py subsumption` records the result.
Status also suggests the review when a milestone's tests have grown far faster
than its code (net test lines over net code lines).

Code follows the `writing-code` guidance: clean up first, reuse what exists,
keep one source of truth, and write tests as a shared baseline with small parts
that each add one thing. It also asks that a type say what the value holds
where it is used: a field only some code paths fill goes on a separate type built
from the base type, a flag that changes a result's shape gets its own function,
and a partial load returns a type holding only what it fetched.

#### Passes

> What passes does this need?
>
> Do an edge-cases pass on BRIEF-4tn8.
>
> Guide me through a security pass.

- One focus at a time: the happy path first, then only the concerns the piece
  needs.
- Each pass lists what it will do in this code, does it (or, in guide mode,
  leaves the writing to you), and commits.
- It ends with a review by only that pass's focuses over only its commits. Fix
  its findings the usual way ("fix F-k3f9 <run label>").

#### Where the feature stands

> What's next?

Covers the feature as well as the review: passes in progress, design questions
to settle first, open items in briefs, and the follow-ups each repository owes
the others. Follow-ups take the same instructions as findings, plus Refine:
"refine BL-k3f9", "ignore BL-m2xq, that screen is gone".

#### A typical review

**1. Start it.**

> Review the branch.

The first time, it asks whether to review this repository or the whole feature
across repositories, and drafts what the branch is for in
`.clerk-dev/branch-notes.md` for you to correct. That statement tells the
reviewers which code is new and which is live, so it is worth a minute. Then it
shows the plan and an estimate, and starts when you say go.

Other ways to start:

> Review the staged changes. / Review my last commit. / Do a quick review of
> the branch. / Review the whole feature. / Review the branch without tech debt.

**2. Read the report** at `.clerk-dev/review.md`: a summary, a table of
findings, and one card per finding, grouped:

| Group                   | What it holds                                                          |
| ----------------------- | ---------------------------------------------------------------------- |
| Fix before merging      | Problems this branch introduced that should not ship                   |
| Worth a look            | Real but less pressing                                                 |
| Already on main         | Not caused by the branch; fix separately, or mark "Fix as noted: fix now" |
| Cleanup and refactoring | Ways to make the touched code smaller, labeled cleanup, simplify, or refactor |
| Credits                 | What the change does well, worth telling its author                    |

Each card says how big the fix is and whether another repository has to change
too.

**3. Decide.** Tick an instruction on each card: Fix as recommended, Fix as
noted (with your notes), Discuss, Defer, Ignore, or Post. Then:

> Triage the review findings.

It fixes each marked finding in its own commit, after running the touched
tests, checks the fix worked, then walks you through the ones marked Discuss.
Or act on single findings:

> Fix F-k3f9. / Fix F-9bz3 and F-m2xq as recommended. / Fix F-p9ws, but keep
> the old parameter name. / Let's discuss F-4tn8.

**Reviewing someone else's pull request.** Tick Post on the findings and
credits you want to tell its author (a note after it can say where: "in the
review body", or "on `src/a.ts:12`"), then:

> Post the review.

It drafts each comment in the author's terms, without local paths, ids, or
scores, and shows the drafts in the card's Posted block for you to edit. Then
`post-review.py` previews every comment with where it lands (a line, a range,
a file, or the review body, with any fallback named) and warnings for
mentions, issue links, and anything that looks internal; it refuses text that
holds what looks like a key or token. On your yes
it adds them to your pending GitHub review, which only you see until you
submit it; posting again skips what is already there and updates what you
changed in that pending review. A change to a comment of a review you already
submitted is public at once, so posting leaves it alone and the preview lists
it under its own heading; sending it is a command you run yourself with `!`,
which asks you to type the pull request number at the terminal. You choose the
verdict: Comment is submitted from the session, but Approve and Request changes
are commands you run the same way. So is Comment when your pending review also
holds comments you drafted on GitHub, since submitting publishes them too (the
preview and the submit step list them first), or when the review body or any
comment in it drew a warning.

A finding carried into a re-review after the author pushed is posted where its
lines are now; when the commits since changed those lines, it goes on the file
instead, and the preview says so.

A posted finding keeps its thread: the next review links it back to the card
and shows the author's replies there. Once you mark it fixed, the report says
its thread is still open, and closing it ("looks fixed", then resolve) is
another command you run at the terminal.

**4. Ask what's next.** It lists the next steps in order: follow-ups another
repository left for this one, findings to decide, fix, or discuss, and commits
no review has read. Say the first one, then ask again. For a feature across
repositories, ask in a session in each repository's worktree.

**5. Before merging.**

> Do a final review pass.

Reads the whole branch fresh and reports only what would hold the merge (a
broken path, a security hole, a rollout that fails), ending with pass or not
pass. Like a good reviewer on the last round, it sets aside new nits and does
not reopen findings you declined or deferred, so the review can end.

#### Where files go

A worktree's `.clerk-dev/` is excluded from git. On top sit the files you open
and edit: `branch-notes.md`, `review.md` (the current review's report),
`review-feature.md` (the feature review's), `pr-description.md`, `feature.md`
(the feature's active records in one file), and `overview.md`. Everything the
plugin keeps for itself (runs, the build log, the backlog's markers, the
records) sits in a hidden ledger directory inside it; the scripts and
skills reach it, and you do not need to. Anything else you put in `.clerk-dev/`,
such as `notes/` or `logs/`, is yours and the plugin never touches it.

#### The slash command

Everything above also works as `/clerk-dev:review` followed by a target and
options; use completion to see what it accepts. The optional repo context
lives at `<git common dir>/clerk-dev/repo-context.md`, one per repository and
shared by its worktrees, yours to edit.

<details>
<summary><b>How it works</b></summary>

- **Building is delegated.** One intake in the session you talk to sizes
  every item that becomes code (a request, a brief's requirements, a pass
  item, a finding, a follow-up) and hands each to one builder agent: Opus for
  code others build on, Sonnet for the rest. It reviews the result, runs the
  tests, and commits, so your session keeps the whole feature in view.
- **A review splits among many small agents**, each on the cheapest model that
  does its job well: Haiku for sizing up the change and matching findings;
  Sonnet for checklist-style reviews and minor findings; Opus for security,
  concurrency, and rollout; Fable, when your account has it, for the calls
  that matter most, such as double-checking major and blocker findings.
  Each reviewer reads only the part of the change it needs, and a re-review
  reads only what changed.
- **Progress lives in files**, never only in the conversation. Say "checkpoint"
  before `/clear` and it writes down whatever is not in a file yet. Prefer
  clearing at a natural boundary to letting the conversation compact, which can
  shorten a skill's instructions mid-task.

</details>

## Development

Once per clone, turn on the checked-in hooks and merge into main with merge
commits, so the version check below can run:

```
git config core.hooksPath .githooks
git config branch.main.mergeoptions --no-ff
```

Every merge into main bumps the plugin version. Before merging, run
`scripts/bump-version.py <patch|minor|major>` on the branch and commit the
change to `plugins/clerk-dev/.claude-plugin/plugin.json`; the `pre-merge-commit`
hook refuses a merge into main whose version is not greater than main's,
and the `pre-commit` hook does the same when a conflicted merge is finished
with `git commit` (`--no-verify` skips either).

Run the whole suite from the repository root with `scripts/affected-tests.py --run --all`, which also records which scripts each test module runs, and the tests a change affects with `scripts/affected-tests.py --run` (Python 3 standard library only). CLAUDE.md says when to run which.
