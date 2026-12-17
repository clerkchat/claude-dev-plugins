# Pull request description style

How a draft looks. One style for every team: the shape a draft takes, the
rules for each of its sections, tables, diagrams, and words, how a template
is filled, and a worked example per shape. `SKILL.md` says how the content is
gathered and checked.

## Shapes

A draft takes one of the shapes below, chosen by the change's kind and its parts. A
part is a piece of the change a reviewer judges on its own: a new route, a
table and what writes it, a DSL, a fix to one code path. A piece too small to
judge alone belongs to the part it serves.

| Shape | When | What the Description holds |
| --- | --- | --- |
| Small | it sits in one place, is a few edits of one kind (a rename, a dependency bump, a refactor with no behavior change), or is one config or registry entry | a "This PR" sentence or bullets, about three sentences in all |
| Fix | it corrects wrong or slow behavior whose cause needs explaining | The problem, then The cause and The fix, or Improvements |
| Feature | it adds or changes one or two parts | a paragraph, then one `###` section per part |
| Multi-part | it has three or more parts | a paragraph and "This PR" bullets, then a Walkthrough of the parts |
| Operational | its point is an operational step: rebuilding topics or tables, moving data, a cutover between versions | the background, the change in a paragraph, then a Rollout |

A fix whose cause needs explaining takes the fix shape however many places it
touches. A change to a request or response field, or to deployed behavior
callers see, is never small: it takes the fix shape when it corrects that
behavior, else the feature shape. Otherwise the smallest shape that fits wins,
so a refactor gets a "This PR" sentence and no part section.

A change whose point is an operational step takes the operational shape
however many parts its diff has, and even when it corrects behavior or changes
what callers see, because a reviewer weighs the step and its order, not the
code that serves it; what callers see goes in its Client-facing changes. The code that only supports the step (a
startup check, a one-time copier, a workflow option) gets no section; the
Rollout step that uses it names it.

The table is everything a shape always has, and the worked examples at the
end show each. Anything else (a TLDR, a snippet, Client-facing changes, a
contents table, a diagram, evidence for a fix) belongs only where its rule
below says, and only when a reviewer would miss it if it were gone. A drafter
told to find one produces a weak one.

The title is its own first section, apart from the body, so the user copies
each into its own field on GitHub. When the template has a Description
heading, the Description fills it; the template's other sections follow the
Description (and the Walkthrough), in the template's order.

Each fact has one home. The Description says why the change exists and what
it sets out to do; each part's section says what changes in that part. No
section summarizes another. A fix's cause is stated once, in the section that
explains it, and the sections after it refer to it rather than explain it
again.

Open questions and known bugs are not in the draft: the skill reports them and
offers them as follow-ups. A discussion item is never a section of the body,
because a reviewer answers it in its own thread. One is written only when the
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

## Title

One line, under about 70 characters, stating the goal: the improvement the
change brings, not the mechanism that brings it. "Change feed: full syncs in a
tenth of the requests", not "Change feed: 1000-row pages and a 10 s limit". No
ticket or PR number, no emoji, no kind prefix.

## TLDR

A `## TLDR` between the Title and the Description belongs when the change has
one headline outcome a reviewer should take away: one sentence in plain, short
words naming it ("A full sync of a team's history was O(n²), now O(n)."). A
small change has none, because its title does that job.

## Description

The Description is a newcomer's first contact with the change. Reviewers range
from the code's owners to people new to it, so it says what the change does in
plain words, and it stays short: a reviewer reads the details in the diff.

- **Stacked on.** When the base is another open pull request's branch, the
  Description's first line links that pull request and says what it holds:
  "Stacked on [#3108](<url>), which renames `contact.data` to `data_old`."
  Otherwise there is no base line: GitHub shows the branch the PR merges into.
- **After the PR.** Every statement describes the state after the PR. The
  context a newcomer needs to place the change (what a table holds, what a
  route serves) belongs; prose about what was missing before does not. A fix
  is the one exception: its problem (and cause) describe the wrong behavior, and
  say plainly that it is the behavior before the PR.
- **Background.** An operational change opens with what forced it, in a
  sentence or two: the incident, the limit reached, or the rollback, with the
  pull request or incident it concerns linked. Work done outside the code to
  make the step possible (a cluster scaled up, a topic created by hand) is
  stated where the change's paragraph needs it, since the diff cannot show it.
- **What it answers.** When the change answers a review comment or an issue,
  the Description links it after the problem, or after the opening paragraph
  when there is no problem: "This was raised in the review of #3004, in [this
  comment](<url>)."
- **This PR.** "This PR:" then bullets, each led by a bold phrase ("**drives a
  voice pipeline as one call**, turn by turn"), carrying the PR's goals only:
  never its parts or its mechanics. Ask who benefits: a bullet that names a
  technique (testing approach, file layout, refactor) is mechanics even when
  phrased as a benefit, and is left out when only the code's maintainers
  benefit.
- **Sibling pull requests**, for several repositories: a bullet list, one per
  repository, with its number and link (else the branch) and what it holds.
- **Stacked on this.** A "Stacked on this:" line names the pull requests
  stacked on this one, each with its number and link (else the branch).
- **Scope change.** When the PR's scope moved from what reviewers have seen,
  a `### Scope change` says what left and where it went.
- **Snippet.** In a small change that is a declaration (a registry entry, a
  config block), the declaration itself, in a code block after the sentence
  that introduces it, belongs only when the diff holds much more than the
  declaration and the declaration says more than a sentence about it would.
  When the declaration is most of the diff, the reviewer reads it there, and
  the draft has no snippet.

A fix's Description opens with **The problem**, a few sentences or a short
numbered list on what goes wrong and for whom. What follows depends on how the
causes relate to the changes, and the first case that applies wins:

- When the change improves performance, or each cause is corrected by a
  change of its own: **Improvements**, one bullet per cause, and The problem
  holds the causes. When The problem numbers its causes, each bullet ends by
  naming the cause it answers ("(cause 2)").
- Otherwise, when one cause takes several changes or one change corrects
  several causes: **The cause** (why), then **The fix** (bullets, one per
  change).

A cache that serves stale rows because two writers race on its key, corrected
by a lock and a version check, takes The cause and The fix: one cause, two
changes. The same cache corrected by the lock alone takes Improvements.

A bullet of The fix or Improvements says what changes for the reader and what
it achieves, in a sentence or two, and leaves out what Words lists under **Only what
the diff does not show.**

Evidence follows in a `###` section named for what it holds (Timings, a
reproduction), as a Before/After table of the measurements and a sentence on
where they were taken. It belongs only when it shows something a reader could
not derive from the change itself: ten times the page size for a tenth of the
requests is arithmetic, not evidence. Each row measures one quantity in one
unit, the same on both sides, and a measurement with no counterpart on the
other side is left out.

### Rollout

An operational change's `###` Rollout, after the change's paragraph, is a
numbered list of the steps at the highest level an operator would say them:
"Stop the clickhouse-sync workers", not the command or its flags. Each step is
one action in one line, with no sub-bullets; a step that runs a sibling pull
request's code links it. After the list, one sentence may say what stays
available as a fallback and until when. How to roll back is left out, because
the author can answer it when asked, unless rolling back is the risk the
change raises.

### Client-facing changes

A `###` section of the Description, in every shape but small, belongs when
routes or fields change for callers. In a fix it follows The fix or
Improvements. It says only
what breaks or changes for callers.

- Input (what callers send) and output (what they get back) get separate
  tables, input first, and a field goes in the table of the direction it
  travels; a field in both appears in both. Each table is introduced with
  every route it applies to, as bullets.
- The tables list only routes that existed before, so their columns are
  Field, Before, After; a new route is described once, in its part's section,
  which this section links to. Every cell is a short phrase, about six words.
  A field the change adds says "absent" before; a removed field's After cell
  says "removed" and names what replaces it.
- A break the tables cannot show (a name checks can no longer read, a behavior
  callers relied on) gets one bullet under the table, led by what callers
  lose.

In a client repository, the section is the API it consumes, named "API fields
the UI reads and writes" (or the client's equivalent), with the server's
routes named.

## Parts

In a feature and a multi-part change, each part gets a `###` section in this
shape, in this order:

- **Heading.** A bare heading, the part's name only, so its GitHub anchor
  stays short and stable (`#conflict-resolution`).
- **Opening.** A plain paragraph, with no bold label, of one or two sentences
  on what the part makes possible. A term the branch coins (with no hits on
  the base) that plain words cannot replace is explained where it is first
  used, in its own sentence, saying whether it is local to the feature or
  general ("'Turn' is a harness term here, not an agent's LLM turn.").
  Naming it in passing explains nothing. Later sections link to the section
  that explains it.
- **Table.** A table belongs when the part adds or changes fields, settings,
  or behavior a reviewer weighs. What is new gets Field | Meaning; Before |
  After (a blank first header, then Before, After) only where something
  existed before, and an empty side says "none". Every cell is a short phrase,
  about six words.
- **Route.** A new route with arguments or a payload a reviewer needs defined
  gets `#### Request`, a Field | Meaning table of what callers send, and
  `#### Response`, the response's shape as an indented outline in a code block,
  with a note only on the fields new to readers. Path placeholders the route
  already shows and standard status codes (304, 404) earn neither section.
- **Examples.** A library, API, or DSL others write against is shown by its
  general shape and two or three examples, taken from the real code and tests,
  that cover its variants. Paging is shown by what a cursor holds and a few
  ordered rows marking the cursor and where the next page starts, never by the
  cursor's encoding, validation, or SQL. A lead-in before each example says
  what it shows, and no sentence after it restates the example.
- **Choices.** A `####` subsection with a comparison table belongs when the
  part adds modes or options a user picks between and a reviewer weighs them.
- **Files.** The key files, as a table in a collapsed block:

  ```
  <details>
  <summary>Files</summary>

  | File | Defines |
  | --- | --- |
  | `src/sync/retry.ts` | `RetryPolicy`, the backoff loop |

  </details>
  ```

  The blank lines inside are needed for GitHub to render the table. One row
  per file, or per few files that define one thing, naming the types and
  functions it defines. Small edits and tests are left out.

A part's section holds nothing else: what Words lists under **Only what the
diff does not show.** stays out, and so do guarantees, which the Description
states when they matter; refactors and cleanups get no section of their own.
A behavior change to code the base already runs is a Before/After row only
when a caller of deployed code sees it: in Client-facing changes, or in the
part it serves. A change no caller sees gets no row, and the Description
states it. Documentation text that falls out of a refactor (descriptions
deduplicated or reworded on routes not yet deployed) is such a change: the
Description states the guarantee the refactor gives (two outputs stay in
sync), and neither how the code arranges it nor the text that moved.

After the last part, the files no part covers get the same collapsed table
under `<summary>Other files, outside any part</summary>`.

## Diagrams

No shape has a diagram by default. A diagram belongs only when it shows a
structure that prose and tables cannot:

- a flow with branches or loops;
- a fan-out from one source to many outputs;
- a path the reader needs to place the change, said to be unchanged when it
  is.

A straight line of boxes naming the parts fails, since the headings already
say it. A diagram that passes but may not help is left out, and the report
offers it.

Draw top to bottom, since GitHub shrinks a wide diagram to the column's
width: a mermaid `flowchart TD` for a flow or a fan-out, and compact ASCII in
few columns for a path:

```
The path a contact change takes to ClickHouse is unchanged:

Postgres
  │  Debezium
  ▼
Kafka
  │  clickhouse-sync
  ▼
ClickHouse
```

## Walkthrough

A multi-part change's parts sit under `## Walkthrough`, in the order a
reviewer follows them. For a change a unit passes through (a request, a job, a
record), that is the order the unit passes them. For a change that serves a
read, it is the layers from the route down, since a read is not a flow. No
sentence summarizes or announces the parts, and there are about six parts at
most.

A contents table belongs when a reviewer would use it to find a part by what
it changes, as with five or six parts; with three parts whose headings say
that, it only previews them. Its columns are Section (an anchor link to the
part's heading) and What changes (a short phrase).

## Words

- **Code-style names.** Branch names, routes, fields, identifiers, and paths
  are in backticks, prose included.
- **Full paths.** File paths are written in full, unless a sentence before
  them says which root they are under.
- **What operators see, by name.** Name the topics, tables, queues, and
  routes callers and operators see; give the internal ones a framework
  derives from them (Kafka Streams changelog and repartition topics, state
  stores) as a count or a total, never as a list.
- **Precise nouns.** Qualify a generic noun on first use (a *background*
  job, an *HTTP* request, a *database* transaction); a reviewer outside the work
  cannot tell which one is meant.
- **The system on every mention.** When a request passes through several
  systems (API pods, Postgres, Redis, ClickHouse), name the system a component
  belongs to on every mention ("a ClickHouse replica", never "a replica"), and
  say what the component is on first use.
- **Only measured or known facts.** No figure derived from an assumed time or
  rate ("about 11 hours" as requests times a guessed latency). A cost the team
  knows is stated as a fact, not hedged.
- **No stronger than the facts.** A read that takes longer is "slower", not
  "slow" or "fails"; a cache holds "the data a query reads", not the whole
  table; a read that is bounded says its bound.
- **Name the path, not "production".** "for live traffic", "in the test runner";
  avoid "in production" when the PR is about test tooling.
- **No bare "Here".** In prose say "This PR" or "This change".
- **The codebase's verbs.** Use the verb the code uses for the action ("dispatch"
  a job, when the code says dispatch), not an invented one.
- **Name the thing.** Say "typed fragments", not "the layer" or "the
  section", when a generic word could mean more than one thing nearby.
- **No lone subheading.** A section with one subsection drops the
  subheading and holds its content directly.
- **Statements stand alone.** Reread each bullet as someone who does not know
  the term, and name the thing: which listing, which route.
- **Plain words before definitions.** Where a term would need defining, say
  the thing in plain words instead. Define only a term the branch coins that
  plain words cannot replace; a term of a tool or store the change only uses
  or configures is not defined.
- **Unambiguous definitions.** Define a new field in its own sentence; no
  appositives or bare pronouns ("its") in a definition, and never what a thing
  is not.
- **Differences as contrasts.** What differs from an older version of the
  same thing is said only where it differs, as a contrast on the field ("the
  name when the version was written; v1 serves the current name").
- **What breaks, not what still works.** Never state that existing behavior
  still works or what is always true (that migrations run before the code),
  and leave out transient effects of a rolling deploy that a client's retry
  covers.
- **A rollout flag once.** Name a rollout flag once, as what gates the
  feature; never describe its on and off responses.
- **No sizes, no later work.** No line counts or sizes of the change,
  anywhere, and no remarks on what later work would take.
- **Named AI agents** (an assistant with a name) are referred to by name or "it", never a pronoun
  inferred from the name.
- **One name per thing**, the same in every draft of a unit, and each draft
  defines the terms it shares with its siblings in the same words, so each PR
  stands alone.
- **No internal ids.** Records, findings, follow-ups, passes, and handoffs
  are not named.
- **No local tooling.** `just` recipes, plugin scripts, and `.clerk-dev/`
  paths are not named.
- **No placeholders.** No `{{...}}`, "TBD", or a template's sample text.
- **No code comments** in code the draft quotes or writes.
- **Only what the diff does not show.** Say what a reviewer cannot see from
  the diff. Leave out the kinds of text read there: algorithms and lengths (a
  hash algorithm and its digest length), mechanics (startup steps
  included), validation rules, metrics, constants, settings, and
  configuration values, why a setting has its value, and how the code keeps
  them in step (name a constant only when a reviewer weighs by it), class
  names in prose a
  reviewer weighs nothing by, refactors and cleanups made along the way, a
  table of contents, and a restated rule.
- **List punctuation.** List items end with no punctuation, or a period when
  they hold full sentences; never a trailing semicolon. A bullet with more
  than one fact gets sub-bullets.
- **No hard wrapping.** Plain Markdown, one line per paragraph and per bullet.
  GitHub turns every newline in a PR body into a line break.

## Template sections

Keep the template's headings, checkboxes, and order, and fill them with real
content; replace its sample text, keep its links.

- Tick the boxes that apply and put the detail in sub-bullets under them.
- Migrations: one line per migration, per store (Postgres, ClickHouse, ...).
- Dependencies: only real deploy dependencies, with their order. For several
  repositories, the deploy order and what depends on what, in the same words
  in every description.
- Testing: how a reviewer can test the change by hand, from what the user
  says (the steps, and what to look for). Without an answer it stays empty.
  Never a list of test files, and no pass counts.

### No template

A repository with no template gets no template sections: no checkboxes for
the kind of change, and no empty Testing heading, because a reviewer reads
the kind from the Description and an empty heading carries nothing. What a
deployer must know goes in a `### Deployment` section of the Description, only
when there is something to say: each new environment variable with what it
sets, one line per migration per store, and the deploy order with what
depends on what, which a repository of several states whether it deploys
first or after. An operational change says it in its Rollout instead.

## Worked examples

Each is cut down from a real PR and stops where the template's sections
begin.

### Small

````markdown
## Title

Write every contact attribute change to contact_attribute_history

## Description

This PR adds a change feed to the `contact_attribute` sync, so every `contact_attribute` change is also written as one whole row to `clerk.clickhouse.contact_attribute_history`, which the api's `contact_attribute_history` table loads.

Sibling pull requests:

- api [#3125](<url>): the table and the public feed route
````

### Fix

````markdown
## Title

Change feed: full syncs in linear time

## TLDR

A full sync of a team's history was O(n²), now O(n).

## Description

### The problem

Before this PR, `GET /public/v2/contacts/changes` scans a team's whole history to return one page. For the largest team, a first page scans 7.19M rows to return 100, taking 9.9 s cold, past the query's time limit. Every later page scans everything after its cursor, so a full sync's cost grows with the square of the team's history.

The ClickHouse projection `arrival_order` sorts `contact_history` by `teamId, _publishedAt, id, _version` for the feed, but two things keep the page query from reading it in order and stopping at the page:

1. **The query orders by `teamId` first.** With `teamId` in `ORDER BY`, ClickHouse Cloud reads the base table and sorts all of the team's rows.
2. **ClickHouse Cloud pins `compatibility = 25.8`.** That turns off top-K dynamic filtering, which is what lets ClickHouse read the projection in order and skip every granule that cannot reach the page.

### Improvements

- The query orders by `_publishedAt, id, _version`, so ClickHouse reads `arrival_order` (cause 1)
- The page query turns on top-K dynamic filtering, so ClickHouse stops after about one granule per part (cause 2)

### Timings

Measured on prod for the largest team:

| | Before | After |
| --- | --- | --- |
| First page, rows scanned | 7.19M | 112k |
| First page, cold | 9.9 s | about 1.2 s |
| First page, warm | 2.0 s | 25 ms |
````

### Feature

````markdown
## Title

Contact attribute history and its public change feed

## Description

Contact attribute values, the custom fields a team defines on its contacts, live in the Postgres `contact_attribute` table. This PR keeps every change of those rows as a version in the ClickHouse table `contact_attribute_history`, written by the sibling cdc PR, and serves the versions as a public change feed beside the contact feed.

Sibling pull requests:

- cdc [#22](<url>): produces one row per `contact_attribute` change

### Client-facing changes

On every v2 change feed, `GET /public/v2/contacts/changes` included:

| Field | Before | After |
| --- | --- | --- |
| `limit` (query) | 1 to 100, default 100 | 1 to 1000, default 1000 |

### Contact attribute changes endpoint

`GET /public/v2/contact_attributes/changes` serves the team's versions from `contact_attribute_history`, oldest published first, with the same cursor paging and auth as the contact feed. It is rolled out per team behind the `Feat.RolloutPublicApiV2` feature flag.

#### Request

| Field | Meaning |
| --- | --- |
| `cursor` (query) | opaque position from `links.next` |
| `limit` (query) | 1 to 1000, default 1000 |

#### Response

```
data[]
  id, teamId
  contactId          the contact the value belongs to
  attributeTypeId    the stable key of the attribute
  attributeName      the name when the version was written; v1 serves the current name
  value              any JSON value; select values are option ids
  _op, _version, _changedAt, _publishedAt
links
  self, next
hasMore
```
````

### Operational

The change also ships a one-time copier and a startup check that refuses to
run without the new topics.

````markdown
## Title

clickhouse-sync: free broker partitions by rebuilding two topic families at 24

## Description

The call sync from #25 was rolled back after its rollout hit the MSK brokers' partition limit.

This PR moves clickhouse-sync's eight 96-partition topics to 24 partitions: the `conversation` and `pipeline_execution` lookup topics and the internal topics of the joins against them. That is 576 fewer partitions per broker once the old topics are deleted. Kafka cannot lower a partition count in place, so the rebuilt topics get new names ending in `-p24`. The old and new topics exist side by side until the old ones are deleted, so the MSK brokers were first scaled up for the partition capacity that takes.

Stacked on this: [#28](<url>), the one-time copier for the rollout, not meant to be merged.

### Rollout

1. Create the new `-p24` topics.
2. Pre-copy the old topics into the new ones with the copier from [#28](<url>), while the workers run.
3. Stop the clickhouse-sync workers.
4. Run the copier again, which copies only what arrived since.
5. Start this new version.

The old image keeps working as a fallback until the 96-partition topics are deleted.
````

### Multi-part

One of the PR's four parts is shown. The diagram passes the test because the
call loops back into the turns.

````markdown
## Title

Pipeline test harness: voice call scenarios

## Description

The pipeline test harness runs a voice pipeline as a call, so a voice pipeline can be tested before it takes real calls.

This PR:

- **drives a voice pipeline as one call**, turn by turn, the way the voice service does on a live call
- **lets the scenario play the voice agent**, either with scripted replies per turn or pinned to an LLM

## Walkthrough

```mermaid
flowchart TD
  A["Scenario input"] --> B["Turns that continue"]
  B --> C["Voice call runtime"]
  C -->|call events| B
  C --> D["Grading and results"]
  D -->|next turn| B
```

### Scenario input

A scenario is a script of turns, and its turns decide whether it runs as a call. A turn is one input to the pipeline, followed by everything the pipeline does until it waits for the next input. "Turn" is a harness term here, not an agent's LLM turn.

| | Before | After |
| --- | --- | --- |
| Turn kinds | `message`, `event` | adds `caller`, a line the caller says |
| Voice triggers | rejected | a call starts with a caller turn |

A call scenario, with the agent's replies scripted on each caller turn:

```json
{ "turns": [
  { "kind": "caller", "text": "Hi, I'd like to reschedule", "agent": "Sure, what day works?" },
  { "kind": "event", "event": "callEnded" }
] }
```

````
