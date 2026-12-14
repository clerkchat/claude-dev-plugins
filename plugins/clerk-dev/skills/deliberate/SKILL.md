---
name: deliberate
description: Weigh the options for one choice with the user and recommend one - what is decided, the questions that would reorder the options, the priority profile, each option in its smallest form, the facts checked, a ranking and what would flip it. Use when the user says "deliberate on", "weigh the options", "help me decide", "what should we do about", or "refine BL-k3f9" / "refine Q-3"; and whenever a skill or the session has a recommendation the user may accept as is (a Discuss or Refine item, a design question, a stopped handoff, a pass or follow-up item, a fix, suggested marks for unmarked findings). It sizes the work itself, so a trivial item costs a sentence of situation and one line. Not for an item marked Fix as recommended; that is decided.
effort: high
allowed-tools:
  - Bash(python3 *)
  - Bash(git log *)
  - Bash(git rev-parse *)
  - Bash(git show *)
  - Read
  - Write
  - Grep
  - Glob
  - Agent
---

# Deliberate

When talking to the user, follow "Talking to the user" in `skills/review/tracking.md`: the feature first, the bookkeeping last or not at all, a choice opening with its situation and a worked example, and ids named: every id (DEC-x7qa, BUILD-9bz3, BL-k3f9, PASS-7qm2, F-k3f9) is said in its short form with a gloss of what it is on its first mention in each message, including in relayed subagent reports, list items, and labels; get the short form and the gloss with `records.py names`.

Suggest a model as "The session's model" in `skills/review/tracking.md`
describes, before the first question.

If this conversation was compacted, re-read this file before going on: a
compacted skill may be cut short, and the steps it drops are the ones that
keep the work safe. Prefer `/clear` at a natural boundary to compaction; the
`checkpoint` skill writes down what is pending first.

One way to weigh a choice before the user makes it, so a finding, a design
question, and a stopped handoff are judged alike. The session runs it and
holds the dialog, since the choice is the user's; an Opus subagent only
prepares the facts for a real choice. It ends when the user decides. Recording the answer stays with the skill that ran
it.

`records.py` below is `${CLAUDE_PLUGIN_ROOT}/scripts/records.py`.

## When it runs

Every recommendation the user may accept as is: a Discuss or Refine item, a
design question, a stopped handoff's question or a choice to settle before
handing off, a pass item, a follow-up, a fix, marks a session suggests for
findings the user has not marked, and the user asking directly. Calling skills
send each such item here without judging whether it needs weighing; step 0
judges that.

Fix as recommended never runs it: the user has already chosen.

## Inputs

- The item: a finding card (its entry in `merged.md`, the verifier's note, the
  user's notes), a design question in a check file, a stopped handoff's question
  with the handoff, a follow-up with its source change, or a pass item.
- The guidance file: `guidance.py <worktree> [--area <area>] --out
  <file>`. Use the one the calling skill wrote when there is one.

## Steps

0. **Size.** Before anything else, decide how much the item needs:
   - trivial: one realistic option, a record or guidance rule already settles
     it, or a wrong pick costs minutes to undo. Give its situation as
     "Talking to the user" in `skills/review/tracking.md` says for a trivial
     choice, then one line with the recommendation and the facts you
     checked, and go to step 7;
   - several items at once: sort them as "Several items waiting" describes;
   - a single real choice: prepare it as a borderline item (step 2 of
     "Several items waiting"), then walk it (step 3 there).
1. **Situation and frame.** Write the situation as "Talking to the user" in
   `skills/review/tracking.md` describes. Then write the frame: in one
   sentence what is decided, and what a wrong choice costs: rework, a
   migration, a contract another repository depends on, behavior users see.
   Pick the worked example, one real input or row or call to play through
   the options.
2. **Decisive questions.** Ask only the ones whose answers would reorder the
   options: is the code deployed or new on this branch, is it in the branch's
   scope, does the codebase have a precedent, is it on a hot path, does it
   cross repositories. Answer each from the guidance file, the records, and
   the code first, with its source. Ask the user only what none of them
   answers.
3. **Profile.** Pick the priority profile the answers imply:
   - net-new code: the plainest shape, reuse, one source of truth (the
     `writing-code` skill);
   - changing live code: "Changing live code" in the `writing-code` skill;
   - a fix outside the branch's scope: propose it, do not change it (Branch
     scope in `skills/review/tracking.md`);
   - a contract across repositories: what each side sends and accepts, and
     the follow-ups the change owes (Follow-ups in `tracking.md`).
   Guidance rules adjust the profile's weights. A decisive answer can override
   the profile; say so when it does.
4. **Options, each in its smallest form.** List the realistic options, usually
   two to four, including Defer, Ignore, or send to the backlog (as an idea or a cleanup)
   when they are real. Shrink each to
   its smallest form before weighing it: the least change that still gets the
   option's benefit. For live code, find it as "Changing live code"
   describes. Judged in the abstract, the right fix often looks riskier than
   its smallest form is, so never weigh a full form against a workaround.
   Play the worked example through each option: what happens to it under
   that option.
5. **Verify.** Check each fact the ranking rests on: a caller count, a
   precedent, whether anything else reads a column. When a fact needs more
   than a few files read, ask one quick `Explore` agent and keep only its
   answer. A fact that turns out wrong sends you back to step 3.
6. **Rank and recommend.** Rank the options under the profile, recommend one,
   and say what would flip the ranking.
7. **After the user decides.** Record the answer where its source records
   answers: the calling skill's recording step, or for a choice the user
   brought directly, a decision record through the `feature` skill. Then check
   whether the answer carries guidance, a rule beyond this item, and route it
   as "Guidance from answers" in `skills/review/tracking.md` describes.
   When the user brought the choice directly rather than through another
   skill, run a closing checkpoint, as "Closing checkpoint" in the `checkpoint` skill describes.

## The decision summary

What the user sees after step 6, in about thirty lines: the situation, the
frame, the worked example, the decisive questions with their answers and
sources, the profile, the options in smallest form with the worked example
played through each, and the ranking with what would flip it. Quote code when it
shows the situation or settles a question.

```
Today the contact importer gives every imported contact a generated id and
drops the id the source system sent. This came up because the merge work
needs to match a re-imported contact to the one already stored, and the
generated id changes on every import.
Deciding: where the importer keeps the source system's contact id.
A wrong choice costs: a backfill of deployed contact rows.
Worked example: HubSpot sends contact 8812 (Ana Ruiz) on Monday and again on
Tuesday after her phone number changed.
- Deployed? Yes: contacts.external_id is on main (git log).
- In scope? Yes: Purpose lists the importer as changed on purpose.
- Precedent? The CSV exporter already reads external_id (exporter.ts:88).
Profile: changing live code.
(a) Set external_id only when the source sends one; other rows unchanged.
    Tuesday's import finds external_id 8812 and updates Ana's row.
(b) A new import_source_id column, read only by the importer.
    Same match, through a migration, and the exporter still sees no id.
(c) Defer: keep generated ids until the merge feature.
    Tuesday's import creates a second Ana Ruiz.
Recommend (a): it adds to what external_id already means and needs no
migration. Would flip it: a reader of external_id that assumes imports
never set it.
```

## Several items waiting

When several items wait for a choice (a discussion queue, a check's open
questions, more than one stopped handoff, a set of suggested marks), sort them
first, then prepare only the borderline ones:

1. Sort in one pass. Gather the facts the items share (the files the next
   handoff touches, the branch's scope, the guidance file) once, and judge each
   item against them as step 0 does. A finding whose `fix` starts "Discuss
   first:" is suggested Discuss, never Fix, except in the reviewer role, where
   it is suggested Post, because the branch's author rules on it (the role table
   in Branch notes in `skills/review/tracking.md`). Settle the obvious ones as step 0
   settles a trivial item, and take them through step 7 with
   the user together. The rest are borderline.
2. For the borderline items, launch one `general-purpose` subagent per item, all in one message, with
   `model: opus` and effort `high`. Give each the item by path,
   or, for a choice raised in this conversation, its context written out in the
   prompt: the choice, the user's stated constraints, the answers they already
   gave, and the options they ruled out; the guidance file; and steps 1, 2, 4, and 5 above as its task, and have it write its prep notes to
   `<scratchpad>/deliberate/<item>.md`: the situation, the frame, the worked
   example, the facts with their sources, the options in smallest form with
   the worked example played through each, and the decisive questions it could not answer.
   It has just read the code, so the situation and the worked example are
   its to write. It does not recommend, and edits no code or records.
3. Walk the borderline items in the calling skill's order. For each, read only its prep
   notes, answer each decisive question it left open from this conversation
   when the user already settled it, and ask the rest. Then pick the profile
   (step 3), verify any fact an answer changed (step 5), rank (step 6), show
   the decision summary, and take the decision through step 7. Drop the item's
   detail before the next.
