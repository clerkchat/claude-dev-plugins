---
name: writing-code
description: How to shape code: refactor first to a clean baseline, reuse and extend what exists, one source of truth, clean abstractions. Use before writing or changing code of any size, and whenever a session writes an inline change itself. Preloaded by the builder agent; handing work off to builders is the building skill.
---

# Writing code

When talking to the user, follow "Talking to the user" in `skills/review/tracking.md`: the feature first, the bookkeeping last or not at all, a choice opening with its situation and a worked example, and ids named: every id (DEC-x7qa, BUILD-9bz3, BL-k3f9, PASS-7qm2, F-k3f9) is said in its short form with a gloss of what it is on its first mention in each message, including in relayed subagent reports, list items, and labels; get the short form and the gloss with `records.py names`.

If this conversation was compacted, re-read this file before going on: a
compacted skill may be cut short, and the steps it drops are the ones that
keep the work safe. Prefer `/clear` at a natural boundary to compaction; the
`checkpoint` skill writes down what is pending first.

Human reviewers of this team's changes keep asking for more reuse, cleaner
abstractions, and less duplication than agents deliver. Lean hard that way.
This is deliberately strong; the team tunes it down if it goes too far.

## Refactor first

Before writing any change, large or small, read the code it touches and ask
whether reshaping that code first would make the change smaller or plainer:

- a helper to extract, so the change and the code already there call it
  instead of each holding a copy;
- a function to split, so the change edits one step instead of threading
  through all of them, when the change on top of it is smaller by more than
  the split adds;
- a data shape to fix, so the change needs no conversions;
- dead code or a leftover option to drop, so the change has fewer cases.

If so, do that refactor first, in its own commits, keeping behavior unchanged
and the tests passing at each commit, and build the change on it; the change's
own commits should read as small additions. Within one handoff, which a
builder does not commit, the refactor and the change share one test run at the
end. If not, say in one line that the baseline is clean.

A refactor counts only when it cuts net lines, the change it prepares
included, or removes a concept: something a reader must hold in mind to follow
the code, such as a state, a flag, a mode, a type, a layer of indirection, or a
special case. Anything else only moves code around and still costs a review. So never extract a helper that
would have one caller, because it adds a name and a jump and removes nothing,
and do not split a function for readability alone. The same holds for a
refactor you propose rather than make: a builder's `refactor:` line, and the
items of a prep or dry pass.

When the change is one part of several (a plan's milestones, a feature's
pieces, a brief's handoffs), look ahead too: read what the later parts will
touch, and prefer the refactor that makes this part and those smaller or
plainer. Keep the look short. When nothing is clear yet, say so in one line and
look again at the next part, when more of the shape is known; do not refactor
for a guess.

This holds at every scale: a feature's first piece, a one-function fix, a
follow-up. Refactoring deployed code still follows the branch's scope (Branch
scope in `skills/review/tracking.md`): when the branch's Purpose does not cover
that code, propose the refactor instead of making it.

## Changing live code

An enabling refactor of deployed code, especially on a hot path, keeps the
same values as new code but weighs them differently: what the paths you did
not touch do matters more than how tidy the change is.

- Add to a decision rather than redefine it. When a function, flag, column, or
  predicate already means something to its callers (`hasId()` meaning "this
  row was inserted"), keep that meaning and add an explicit signal for the new
  case. Changing what an existing signal means changes every caller at once,
  including the ones you did not read.
- Make the new condition opt-in, with a default under which every path you did
  not touch behaves exactly as before. The old behavior is the fallback.
- Before changing a branch, find its live callers and say how many take it.

Before calling the clean fix risky and offering a workaround instead, find the
fix's smallest form: the opt-in flag, the added signal, the precedent the
codebase already has. Present that version next to the workaround, with the
argument for its safety. Judged in the abstract, the right fix often looks
riskier than it is.

## Reuse

- Before writing any helper, type, validator, query, or pattern, search the
  codebase and its shared libraries for one that exists. Search by behavior,
  not name: the verbs, the types it takes and returns, the distinctive calls
  inside it. Look first in the shared libraries (`libs/`, `packages/`,
  `shared/`, `common/`, `core/`, `utils/`, the workspace packages and path
  aliases in the manifests).
- Use what exists. When it nearly fits, extend it (the option or case to add)
  rather than write a near-copy. When your code is the more general of the two,
  move it into the shared place and have the old one call it.
- Do things the way the codebase already does them: one way to handle errors,
  wire dependencies, build queries, lay out modules. A second pattern needs a
  reason, even when it is nicer.
- Modules depend in one direction. A lower module never imports or loads a
  higher one, and a lazy reference does not exempt it: an import inside a
  function, a `require()` or `import()` at call time, a loader such as
  `importlib` or `load_script`, and a dependency-injection or service-locator
  lookup all hide a dependency from readers and tools, so each counts as an
  import. When two modules need each other, move the shared part down into a
  module both import, or pass the caller's function in, because either breaks
  the import cycle where a lazy reference only hides it.
- When the repository checks import cycles mechanically (a linter rule such as
  `import/no-cycle`, madge, or a test over the import graph), that check is the
  source of truth: write code it accepts, and do not re-derive what it covers.
  A rule that forces imports to the top of the file only removes the lazy-import
  hiding place and does not detect a cycle, so where it is the only check,
  trace the cycles by hand.
- Name a module, class, or directory for what it holds or does, in the
  domain's words, never as a bucket name: `helpers`, `utils`, `util`,
  `common`, `misc`, `shared`, `core`, `lib`, `tools`, `support`, `kit`. A
  bucket name describes the container and not its contents, so the file grows
  across unrelated concerns. When a file collects things one name cannot
  cover, split it by concern instead of naming the bucket. A domain term that
  happens to match (a `tools` module holding an agent's tool definitions) is
  not a bucket, and neither is a name the workspace or language sets (a
  monorepo's `libs/` or `packages/` root, Rust's `src/lib.rs`). The rule
  applies to the file or directory that directly holds the code, not its
  ancestors. Adding to an existing bucket beside its siblings is fine because
  that is where the codebase keeps such code, but a new concern goes in a
  module named for it rather than into the bucket. Searching such directories
  for code to reuse stays right where they exist.
- Before creating a file, name the existing directory and role suffix it
  belongs to (`queries/`, `guards/`, `*.query.ts`). When none fits, say so in
  the report as a deviation or question instead of placing it at the module
  root.

## One source of truth

- When a change would repeat logic, including logic repeated across files and
  across the code you are adding, remove the repeat in this order: delete the
  copy nothing needs, since one source may already hold the answer; inline a
  copy that has one caller; and only then extract the shared abstraction.
- No hand-kept lists, enums, schemas, or constants that must stay in sync with
  another; derive one from the other.
- Abstractions at the right level: no framework for one caller, no wrapper
  around one call, no parameter added to a shared type because one function
  needs it.
- Before adding a fallback, find where the value is written. When one source
  already holds the resolved value, read only that source.

## Types that match the value

A type says what the value holds where it is used. A type that claims more than
its value holds lets code read a field that was never filled, and nothing fails
until runtime.

- A field that only some code paths fill goes on a separate type that only those
  code paths return, built from the base type so the base type's fields are
  declared once. An optional field on the base type says "may be absent", not
  "absent unless loaded this way", so every reader must guess which. An
  optional field whose absence is a state of the value itself, such as a
  nullable column, stays optional, because it already says what the value
  holds. The separate type adds a type that only its own readers see and
  removes a state, filled or not, that every reader of the base type had to
  hold in mind, so it counts as a refactor that removes a concept.
- When an argument, such as a flag or a mode, changes the shape of a result,
  that case gets its own function or method, not one signature that varies by
  mode. A TypeScript overload is one
  instance: its signature is checked only against the implementation's
  signature, not against what the body returns, so a wrong shape compiles.
- A partial load returns a type that holds only what it fetched, because typing
  it as the full type promises fields it never read.

```ts
type Contact = { id: string; name: string };
type ContactWithNotes = Contact & { notes: Note[] };

interface ContactStore {
  find(id: string): Promise<Contact>;
  findWithNotes(id: string): Promise<ContactWithNotes>;
}
```

## Edge cases the code already tolerates

When a change meets an edge case, settle it in this order:

1. A handoff, a brief requirement, or a user's decision that names how to
   handle the case is followed, and nothing is raised, because the user has
   already ruled on it.
2. Otherwise a rule in the guidance file that covers it is followed, and
   nothing is raised.
3. Otherwise read the sibling code, the code of the same kind in this
   repository that meets the same case (the other webhook handlers, the other
   importers), and count where most of it goes, never a lone outlier. When most
   siblings handle the case, handle it their way.
4. When most siblings leave it unhandled, or they are split, leave it
   unhandled in your change and raise it, because whether the gap is
   acceptable is the user's ruling and not yours. A raised edge case gives the
   case, the consensus (how many siblings handle it and how many leave it,
   with one `path:line` per side), and what handling it would take. A builder
   reports it on its `edge cases raised:` line; code written in the session
   records it as "After each handoff" in the `building` skill records that
   line.
5. A case with no sibling code is handled as any edge case is.

## Rerun first

The section above decides whether a failure is handled; this one decides how.
A step is a unit of work that runs as a whole and can be started again: a
job, a handler, a migration, a restore. A defense is code that handles one
failure of a step: a guard, a refusal, a sweep, a pre-check, or a compensating
step. A rerun converges when it leaves the state an unbroken run would have
left, however far the failed run got. An effect is sending a message, placing
a call, charging money, notifying a person, or writing to a customer's
system, and a step is rerun-safe when a rerun repeats no effect: it reaches
none, or every effect it reaches already sits behind something that keeps a
repeat from reaching people (an idempotency key the provider enforces, or a
sent marker committed before the send). A marker written after the send does
not count, because a failure between the send and the write repeats the send.
A rerun handles a failure only when something starts it, such as a retrying
queue, a client's retry, or a sweep that restarts stuck steps, so the code that
starts it belongs to the rerun and is not a defense.

For a failure of a rerun-safe step, make the rerun converge, see that
something starts it, and add no defense, because a converging rerun handles
every failure of the step at once while a defense handles one. Add a defense
only with the reason the rerun cannot be made to converge, and give that
reason where the defense is proposed or reported. A rule in the guidance file
that names a defense is followed as written.

A step that is not rerun-safe is never rerun to recover, because the rerun
repeats the effect, so its defense stays, with the effect as its reason. When
only one part of a longer step reaches the effect, split the step so that
only that part keeps a defense and the rest is rerun.

## Tests

Agents tend to write a test as one long method that builds everything, runs
several scenarios, and asserts along the way. Write tests the way the rest of
this skill writes code: a shared baseline, then small parts that each add one
thing.

- Group tests by the unit or behavior under test (`describe`, a test class,
  subtests). Put the baseline every test in the group needs (the subject, its
  collaborators, default data) in the framework's setup hook: `beforeEach`,
  `setUp`, a pytest fixture, a helper each subtest calls.
- One scenario per test. A test states only how its scenario differs from the
  baseline, does one thing, and asserts that one thing's outcome.
- When several tests share a condition, give the condition a nested group whose
  setup hook applies it, and name the group after it.
- Name groups and tests so they read as a spec: "when the contact is archived",
  "rejects the update".
- Build test data with the repository's factories or builders, or add one,
  rather than repeating object literals.
- Persist test data with the factory's persisting method (`create()`), not by
  building the object and inserting it by hand.
- Call a helper with its defaults, and pass an argument only when it changes
  the outcome; an argument that only narrows what the default already does is
  noise.
- Put imports at the top of the file; a lazy or dynamic import needs a stated
  reason.
- Assert the same thing about the same subject once.
- Keep what matters to a test visible: a reader should see, from the test and
  the nearest setup hook, every input its assertion depends on. Do not hide a
  scenario's deciding input three hooks up.
- When the test file you extend is itself written as long methods, restructure
  the tests your change touches first, as in Refactor first.
- Tests follow their defense. A change that removes a defense removes, in the
  same commit, the tests that exercise only that defense, because they would
  pin a behavior the code no longer has; a kept defense keeps a test that
  reaches it.
- The failures of a rerun-safe step (Rerun first) get one convergence test
  instead of one test per failure: fail the step part way, rerun it, and
  assert the state an unbroken run leaves, because the rerun handles every
  failure the same way.

The same shape in any framework; in Jest, instead of one test that creates a
contact, updates it, archives it, and updates it again:

```ts
describe('ContactService.update', () => {
  let contact: Contact;

  beforeEach(async () => {
    contact = await contactFactory.create({ name: 'Ada' });
  });

  it('saves the new name', async () => {
    await service.update(contact.id, { name: 'Grace' });
    expect(await repo.findOneBy({ id: contact.id })).toMatchObject({ name: 'Grace' });
  });

  describe('when the contact is archived', () => {
    beforeEach(() => service.archive(contact.id));

    it('rejects the update', async () => {
      await expect(service.update(contact.id, { name: 'Grace' })).rejects.toThrow(ArchivedContactError);
    });
  });
});
```
