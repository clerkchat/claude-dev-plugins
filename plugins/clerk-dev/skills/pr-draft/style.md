# Pull request description style

How a draft looks. `SKILL.md` says how its content is gathered and checked. A
plugin-scope note is folded into this file by replacing or tightening a rule,
never by adding one.

## The smallest draft

A first draft holds exactly the **smallest draft**:

- the title;
- the **opening sentences**: one to three sentences stating the outcome the
  change achieves, never the mechanism;
- the deploy facts: the template's sections filled, or with no template a
  `### Deployment` section of new environment variables, one line per
  migration per store, and the deploy order, only when it has something to
  say;
- a "Stacked on" line when the base is another open pull request's branch,
  and a "Stacked on this" line naming the pull requests stacked on this one;
- a link to the review comment or issue the change answers, in the opening
  sentences;
- the sibling pull request list, in a unit of several repositories;
- one sentence per break callers see, never a table, a break being what
  `skills/review/commits.md` calls one.

An **opt-in section** is any other section. The **reviewer-question test**
asks of a piece of text: would a reviewer who has read the opening sentences
and the diff have to ask the question this text answers? Text that fails it
stays out. Of the opt-in sections only Rollout and The cause join a first
draft, as their rules say; the rest wait until the author adds them.

Open questions and known bugs stay out, because the skill reports them. A
discussion item is never a section of the body, because it is answered in its
own thread.

## Title

One line under about 70 characters, stating the improvement, not the
mechanism: "Change feed: full syncs in a tenth of the requests", not "Change
feed: 1000-row pages and a 10 s limit". No ticket number, emoji, or kind
prefix. It is its own first section, `## Title`, so the user copies it apart
from the body.

## Opening sentences

They fill the body's `## Description`, before a template's other sections.
Like the title, they say what a reader or caller gains, in plain words,
naming at most the one change a deployer would name. They describe the state
after the PR, except that a fix says plainly what went wrong before.

- "Stacked on [#3108](<url>), which renames `contact.data` to `data_old`."
  opens the Description.
- "This was raised in the review of #3004, in [this comment](<url>)." follows
  the outcome.
- "Stacked on this" and the sibling list name each pull request by number and
  link, else by branch, and a sibling by what it holds.

## Opt-in sections

### Rollout

Rollout joins every first draft of a change whose point is an operational
step (rebuilding topics, moving data, a cutover), because its reviewer asks in
what order to run it. It numbers the steps as an operator says them ("Stop the
clickhouse-sync workers", not the command), one line each. Work done outside
the code is a step, and code that only serves a step goes unmentioned. A
closing sentence may name the fallback; rolling back is left out unless it is
the risk.

### The cause

The cause joins a first draft of a fix only when the diff does not make the
cause obvious. It says once why the behavior before the PR was wrong, in a few
sentences or a short numbered list.

### Parts

A part is a piece a reviewer judges alone, such as a new route. Parts sit
under `## Walkthrough` in the order a request passes them, or for a read from
the route down. Each has a bare `###` heading, a sentence or two on what it
makes possible, and a table only for fields or behavior a reviewer weighs
(Field | Meaning, or Before | After). A contents table belongs only with five
or six parts.

### Client-facing changes

Field | Before | After tables for routes that existed before, input then
output, each introduced with its routes. A cell is about six words; an added
field is "absent" before, and a removed one "removed" after, naming its
replacement. A new route belongs to its part, and the break sentences stay
under the tables.

### Timings

A Before/After table of measurements and where they were taken, only for what
a reader could not derive: ten times the page size for a tenth of the requests
is arithmetic. Each row is one quantity in one unit.

### Diagram

A diagram shows what prose cannot: a flow with branches or loops, a fan-out,
or an unchanged path the reader needs to place the change; a line of boxes
fails. Draw top to bottom, as a mermaid `flowchart TD` or compact ASCII,
since GitHub shrinks a wide one.

### TLDR

A `## TLDR` before the Description: one plain sentence naming the headline
outcome ("A full sync was O(n²), now O(n).").

### Snippet

A declaration (a registry entry, a config block) in a code block, only when
the diff holds much more than it and it says more than a sentence would.

## Words

- **Code-style names.** Branch names, routes, fields, identifiers, and full
  paths go in backticks.
- **Name the thing.** Name the topics, tables, and routes operators see, the
  system on every mention ("a ClickHouse replica"), and "typed fragments",
  not "the layer"; count a framework's internal topics.
- **Only known facts, no stronger than they are.** No figure from an assumed
  rate, no hedge on a known cost, and "slower", not "fails".
- **Plain words first.** Define only a term the branch coins that plain words
  cannot replace, in its own sentence.
- **The codebase's verbs**: "dispatch" when the code says dispatch.
- **One home per fact.** No section restates another.
- **One name per thing**, the same in every draft of a unit.
- **What changes, not what still works.** No behavior that still works, no
  rolling-deploy effect a retry covers, and a rollout flag named once.
- **Name the path, not "production"** ("for live traffic"); "This PR", never
  a bare "Here".
- **Only what the diff does not show.** Leave out algorithms, mechanics,
  validation rules, metrics, constants, settings and their reasons, class
  names, refactors made along the way, and a restated rule.
- **Nothing internal.** No record ids, local tooling (`just` recipes,
  `.clerk-dev/` paths), sizes, later work, placeholders, or comments in quoted
  code.
- **Named AI agents** are "it" or their name, never a pronoun from the name.
- **No lone subheading.** A section with one subsection holds its content.
- **List punctuation.** None at the end, or a period after full sentences;
  never a semicolon.
- **No hard wrapping**, because GitHub turns every newline in a body into a
  line break.

## Template sections

Keep the template's headings, checkboxes, order, and links, and replace its
sample text with real content.

- Tick the boxes that apply, with the detail in sub-bullets.
- Migrations: one line per migration, per store.
- Dependencies: only real deploy dependencies; in a unit of several
  repositories, the deploy order and what depends on what, in the same words
  in every draft.
- Testing: how a reviewer tests the change by hand, from what the user says,
  else empty; never test files or counts.

### No template

No checkboxes and no empty Testing heading, because a reviewer reads the kind
of change from the Description. In a unit of several repositories the
Deployment section says whether this one deploys first or after. An
operational change gives the order in its Rollout instead.

## Worked examples

A whole description with its template. The smallest draft had the first
paragraph alone; the author added the second.

````markdown
## Title

Capture lead deletes and TOASTed updates in the lead change logs

## Description

This PR sets the Postgres `lead` table to `REPLICA IDENTITY FULL`, so the lead change logs capture lead deletes and updates that leave a TOASTed `fields` value unchanged.

The ClickHouse view `lead_field_olap` supports the existing `/olap` lead queries from the lead history tables.

## Type of change

- [ ] Bug fix (fixes an issue)
- [x] New feature (adds functionality)

## Checklists

### Deployment
- [ ] New environment variables are required for the code to run?
- [x] PR contains database migrations. Migrations should be [run before the PR is merged](<url>)
  - ClickHouse: `1797025687_lead-tables--delete-rows.sql`, run first in every environment; applied early it changes nothing
  - Postgres: `LeadReplicaIdentityFull1797024514000`, no table rewrite
- [x] Any other FE or infrastructure dependencies?
  - Every lead update and delete now writes the whole old row to the WAL, so watch WAL volume and replication slot lag after the Postgres migration
  - Each update record now carries the whole old row and the whole new row; the Kafka topic `clerkapi.public.lead` already allows 4 MB records, and the largest lead row is about 3 KB

# Testing
````

A Rollout:

```markdown
### Rollout

1. Create the new `-p24` topics.
2. Pre-copy the old topics into the new ones with the copier from [#28](<url>), while the workers run.
3. Stop the clickhouse-sync workers.
4. Run the copier again, which copies only what arrived since.
5. Start this new version.

The old image keeps working as a fallback until the 96-partition topics are deleted.
```

A Client-facing changes table:

```markdown
On every v2 change feed, `GET /public/v2/contacts/changes` included:

| Field | Before | After |
| --- | --- | --- |
| `limit` (query) | 1 to 100, default 100 | 1 to 1000, default 1000 |
```
