# Punchcard verify

The full review in `SKILL.md`, next to this file, ended with findings, and
the author pushed fixes. Verify is the next look at that change. It is a
different job, not a smaller full review: it answers three questions about
the fixes and nothing else, and it gets two rounds. After that, a human
decides.

What verify does not redefine, it takes from `SKILL.md` as written there:
the gate, the scope rule and the severities; Pass 1 and Pass 2; the fan-out
rule in step 4; the scratch directory, the read-only user tree and the rule
on code that kills processes in step 3; the finding format; "Before you
render, check these five"; the end order in step 9; File mode; Posting to a
PR/MR. Read them there. This file names them and does not repeat them.

## Three questions, nothing else

**1. Was each finding fixed?** For every blocker — the full review's and
any a fix introduced since, those already `✅` in round 1 included, because
a later fix can undo an earlier one — and every other finding the fixes set
out to close, re-run the proof it stood on, at the new `HEAD`: the repro or
probe, the input of its `# 💥 Probe:` / `# main`–`# this PR` block, each row
of the missing-tests card. A finding the review proved by reading — a
duplication, a dependency edge — is checked by the command that shows it now:
the grep that finds one copy, the import list. `✅ fixed` is given only on an
execution that shows the card's target invariant holding, all of it — drawn
solely from its `🟢 TARGET SHAPE (sketch)` opening comment, the missing-tests
`🟢 **Target:**` line, or the `Fix:` line on older pre-upgrade reviews —
checking the invariant itself, never whether the author copied a sketch's
syntax or illustrative `🟢` notes: when the target invariant names a case a
test must cover, that test exists at `HEAD` and goes red with the fix
reverted. Changed lines are not evidence. A diff that touches the cited
line proves only that someone touched it.

Then one sibling input for each blocker that passed (11.5). A fixer reads
the reviewer's probe, and the cheapest fix is a guard keyed to the exact
input that was reported — the symptom patched where it surfaced, the fault
never found. The sibling exercises the same target invariant and is not the
reported input: the neighboring edge case (an empty list where the review reported
`None`, the boundary on the other side), the same rule at a sibling call
site or in the other copy, a second path that reaches the same value. Pick
it from the card's target invariant and the code the earlier review read, before you read
the fix — a sibling chosen after reading the patch tends to be one the
patch handles. The reported input passes and the sibling breaks the
invariant: the finding is not fixed, it is
`❌ still open — fix keyed to the reported input`, and its card shows the
sibling run.

**2. Did a fix break something?** Read the fix delta — what changed between
the reviewed head and `HEAD`, pinned in step 3 below — with Pass 1 and
Pass 2, using the whole repository as context: every value the fixes alter,
traced to its last consumer; every guarantee they remove, followed to its
new home. A card's cause is a line in the fix delta; its damage may land
anywhere the trace goes. Run both passes inline unless the fix delta itself
trips `SKILL.md`'s fan-out rule — then two finders in parallel, as step 4
there describes, each handed the verify context pack. A candidate goes
through the gate and becomes a card only as a BLOCKER: a fix that broke
something is a blocker by definition. A design cost the fixes add without
breaking anything belongs to `/punchcard:design`'s re-read ahead of verify;
here it stays one clause in the `Not part of this verify:` line.

**3. Is a fix fighting its mechanism?** "Same mechanism" has one test: the
new blocker from question 2 violates the invariant an earlier finding
named — the target invariant of a blocker this loop has been fixing, in this
round or an earlier one, or the invariant a DESIGN finding of the full
review named as the root cause. Hold that invariant against the new
blocker's failing run. The run violates it: same mechanism. Then no patch
is asked for. The verdict is `🔴 Wrong shape. Stop patching <X>.`, where
`<X>` names the code being patched; the card cites the earlier finding by
number, and its `🟢 TARGET SHAPE (sketch)` is **comments-only** — stating the
invariant, the real owner, and what must stop, with zero proposed code. A
second fix breaking the first one's invariant says the mechanism is the
defect, and a third patch will not change that.

A sibling failure under question 1 is not this test. That is the same
finding still open — a fix not finished — and it gets another round while
one is left.

**Nothing new on code already read.** Verify never raises a card on code
the full review read and the fix delta left alone. Something noticed there
is at most one line at the end, `Not part of this verify: …`, never a card,
and it never moves the verdict. Without this rule every round finds
something new, and the loop never ends.

## Two rounds, written down

The round is stored with the review, never in a session: the next verify
often runs in another session, or in another agent. One hidden line
carries it:

```markdown
<!-- punchcard verify <round>/2 sha=<head_sha> base=<base_sha> -->
```

`sha` is the `HEAD` the run read and `base` the merge-base it measured
against, both full shas. The full review writes `0/2`. The first verify
writes `1/2`, the second `2/2`. There is no third.

In a posted review it is the second line, under `<!-- punchcard -->` and
above the credit line — the lookup matches a body that starts with
`<!-- punchcard -->`, so that line stays first. In a File-mode review it is
the file's first line. A review rendered in the conversation has no hidden
line: there the full review's shas are the ones its context pack pinned in
this conversation, and each verify render carries its round and shas in
its visible verify line (see Render). Below, "the marker" is whichever of
these holds the record.

## Process

1. **Find the earlier review**, in this order:
   1. Posted on the PR/MR — the target's, or the open one for the current
      branch: the body that starts with `<!-- punchcard -->`, found the way
      `SKILL.md`'s update-in-place rule finds it.
   2. A File-mode review the caller names: `--review <path>`, or a path in
      the prompt. When `<output-stem>-probes/` sits next to it, its probes
      are the proofs to re-run — each names its finding and how to run it.
      The sibling input is still yours to add.
   3. This conversation, or review text pasted into it.

   No earlier review: say so in one line and run the full review in
   `SKILL.md`. Found, but its round and shas cannot be read off it — a
   review posted before verify existed, a paste without them: one line
   saying so, then the full review. Either way that review writes `0/2`
   and ends as a full review does, with no `Next:` line.

2. **Read the state.** In this order, first match wins.
   - `HEAD` is the marker's `sha` (for uncommitted work, the first bullet
     of step 3 says what that means): nothing has moved. Reply with one line,
     "`HEAD` is still `<sha>`, the commit the last Punchcard run read.",
     and stop. Run nothing, post nothing. This line is not a render and has
     no `Next:` line: the last render's still stands.
   - The round is `2/2`: no third round, ever. Run nothing, post nothing;
     read the last line of the stored render and reply with two lines.
     - `Next: stop — hand to a human.` there, so a blocker remains or
       broke:

       ```markdown
       🔴 Two of two verify rounds spent; #N still blocks at `<sha>`.
       Next: stop — hand to a human.
       ```

     - `Next: merge.` there, so the commits since `<sha>` have had no
       review, and verify cannot give them one:

       ```markdown
       Two of two verify rounds spent; the commits after `<sha>` are unreviewed, and a full review starts over at 0/2.
       Next: stop — hand to a human.
       ```

   - Otherwise this run is round `<k+1>`.

3. **Pin the fix delta.** `<reviewed>` is the marker's `sha`, `<base>` its
   `base`, and `<new base>` the merge-base of `HEAD` with the target branch,
   pinned as `SKILL.md` step 3 pins a base.
   - First, uncommitted work: `<reviewed>` is a `git stash create` commit,
     its subject starting `WIP on`. It is never an ancestor of anything, so
     the bullets after this one do not apply. `HEAD` in this file means the
     tree as it is now — a fresh `git stash create`, or `HEAD` when nothing
     is uncommitted. Two stash commits of one tree have different shas, so
     "nothing moved" in step 2 is `git diff --quiet <reviewed> <now>`
     exiting 0. While `HEAD` is still `<base>`, the fix delta is
     `git diff <reviewed> <now>`. `HEAD` moved — the work was committed, or
     something was pulled — and no diff separates the fix from the rest:
     fall back.
   - `git cat-file -e <reviewed>^{commit}` fails: the reviewed head is not
     in this clone. Fetch it once (`git fetch origin <reviewed>`); still
     missing, fall back.
   - `git merge-base --is-ancestor <reviewed> HEAD` exits 1: history was
     rewritten — amended, rebased, squashed or force-pushed. The verify
     line says so.
   - `<new base>` is `<base>`: the fix delta is `git diff <reviewed> HEAD`,
     the two trees, whether or not history was rewritten.
   - `<new base>` moved — a rebase onto the target, or the target merged
     in: upstream's changes now sit between `<reviewed>` and `HEAD`. One
     check decides whether the fixes can be told apart from them: the
     files of `git diff --no-renames --name-only <base> <new base>`
     against the PR's files, the same command over `<base> <reviewed>` and
     over `<new base> HEAD`, together. `--no-renames` is not optional: an
     upstream rename otherwise lists only the new path, and the overlap
     goes unseen. No file in common: `git diff <reviewed> HEAD -- <the PR's files>`
     is the fix delta exactly, and the passes read that. After a rewrite,
     also run `git range-diff <base>..<reviewed> <new base>..HEAD` and say
     in the verify line what it shows — commits kept (`=`), changed (`!`),
     dropped (`<`), added (`>`). It is the record of the rewrite, not the
     delta: it reads commit by commit, and a squashed or reworded commit
     can come out as a `<`/`>` pair of whole commits instead of the change
     between them. A file in common: the base moved under the PR's own
     files, and no diff separates the fix from upstream. Fall back.

   Falling back is one line naming why — "History was rewritten and
   `<reviewed>` is gone; running a full review.", "The base moved under
   `<file>`; running a full review." — then the full review in `SKILL.md`,
   which writes `0/2` and ends as a full review does, with no `Next:` line.
   Never loop silently.

4. **Prepare once.** `SKILL.md` step 3, with these two trees:
   `scripts/scratch.sh init <repo> <reviewed> <HEAD sha> --pid $PPID`. Its
   `base` worktree is the reviewed head, its `head` worktree the new `HEAD`.
   Experiments get `exp-<n>` worktrees off `head`, as there: to revert a fix,
   `git checkout <reviewed> -- <file>`; to revert the PR's change for a
   missing-tests row, `git checkout <base> -- <file>`. The context pack is
   the earlier review's source and round; `<base>`, `<reviewed>` and `HEAD`
   with their tree paths; how the fix delta was pinned and whether history
   was rewritten; its files with `+/-` counts; the one-test command and how
   to run one input at `head`; what is known not to run; the rule on
   code that kills processes, word for word, with the profile's full path.

5. **Ask the three questions.** When question 2 fans out, answer question 1
   while the finders work — never end the turn while one runs. Question 3
   goes last; it needs question 2's blockers.

6. **Verdict and render**, below.

7. **End** in `SKILL.md` step 9's order: the last execution has finished;
   "Before you render, check these five" runs on every card while `head`
   still exists; the render is written outside the scratch directory;
   cleanup; then the render is shown, written or posted.

## Verdict

Pick by the worst 🔴 row, then by the round:

- `✅ Verified. Ship.` — every 🔴 row is `✅ fixed`, sibling included, and
  the fix delta broke nothing. 🟡 and 🔵 rows do not hold it back, filed,
  deferred or still open. Last line: `Next: merge.`
- `🔴 Wrong shape. Stop patching <X>.` — question 3 fired, in either round.
  Last line: `Next: stop — hand to a human.`
- `🟠 Ship after #N.` — a 🔴 row is still open or not shown fixed, or the
  fixes broke something by another mechanism. Round 1, last line:
  `Next: fix #N, then verify (1 of 2 left).` Round 2, last line:
  `Next: stop — hand to a human.` — the heading says what still blocks,
  the last line who acts on it.

`#N` lists every blocking number:
`Next: fix #2 and #5, then verify (1 of 2 left).` Numbers never change. An earlier finding keeps its number in every round,
and a blocker a fix introduced takes the next free one, so a `Next:` line
names the same finding wherever it is read.

The `Next:` line is the render's last line, always: after the
`Not part of this verify:` line and after File mode's `Probes:` line. It is
a contract with whatever agent drives the loop, so it is copied exactly,
and like the verdict lines it stays in English in any conversation
language.

## Render

The verdict heading and its one-sentence readout, as in `SKILL.md`; the
verify line; the status table; the cards; the closing lines.

````markdown
## 🟠 Ship after #2.

#1 is fixed and proven; #2's fix holds for the input the review reported and not for an empty batch, so it still blocks.

Verify 1/2 · `a1b2c3d` → `e4f5a6b` · base `0f9e8d7`

| # | finding | now |
|---|---|---|
| 1 | 🔴 A retried payment is charged twice | ✅ fixed — the review's repro charges once at `e4f5a6b`; sibling: a retry after a timeout charges once too |
| 2 | 🔴 A batch with no items commits a partial ledger | ❌ still open — fix keyed to the reported input |
| 3 | 🟡 The ledger rule lives in two modules | ➖ filed (#88) |

### 🔴 2 · A batch with no items commits a partial ledger

`src/ledger/batch.py:84` · The reported `None` case now passes, but the sibling `[]` input still commits a header row with no entries (*Martin Kleppmann & Chris Riccomini, Designing Data-Intensive Applications*):

```python
# 🔴 NOW IN PR — src/ledger/batch.py:84 (commit_batch at e4f5a6b)
if items is None: return                        # ← guards None only, not []
header = db.write_header(batch_id)              # ← runs on empty list []
for item in items: db.write_entry(header, item) # ← 0 iterations; partial ledger left behind
```

```pycon
# e4f5a6b
>>> db = InMemoryLedger()
>>> commit_batch(db, "b-1", [])
>>> (db.header_count("b-1"), db.entry_count("b-1"))
(1, 0)
```

```python
# 🟢 TARGET SHAPE (sketch) — reject empty or None batches before any write; non-empty batches commit atomically:
if not items: return                            # 🟢 must reject both None and [] before write_header
# ... write header and entries inside one transaction
```

Next: fix #2, then verify (1 of 2 left).
````

**The verify line** names the round, the reviewed head, `HEAD` and the
base, short shas. After a rewrite it adds what happened, in a clause:
"history rewritten: rebased onto `9c8b7a6`, one commit changed". In the
conversation this line is the round's record — the next verify reads it.

**The status table** has one row per finding of the earlier review, in its
numbering, then one per blocker the fixes introduced. The `finding` cell
is the severity marker (`🔴`/`🟡`/`🔵`) and the title, copied verbatim. The
`now` cell is one of:

- `✅ fixed` — what ran and what it showed, then the sibling input and that
  it held;
- `❌ still open` — what the run at `HEAD` shows; for an overfit fix,
  `❌ still open — fix keyed to the reported input`;
- `❌ not shown fixed` — what could not run, and why. Never ✅ without a
  run: a fix nobody executed is a claim, and it blocks like an open one;
- `➖ filed (#N)` — a non-blocking finding the author moved to an issue;
- `➖ deferred (DESIGN)` — a non-blocking finding left as it is, by choice
  (`(QUESTION)` for a question).

A blocker the fixes introduced shows `❌ new` and its card.

**The cards** are those still in play: each 🔴 row still open or not shown
fixed, and each `❌ new` blocker the fixes introduced. The finding format is
`SKILL.md`'s (`🔴 NOW IN PR` showing the run at `HEAD` — the reported input,
or the sibling that broke — plus the earlier card's caption citation and
target contract kept unchanged). For an open card from an older pre-upgrade
review that used `> 🔧 **Fix:**`, keep its `Fix:` line verbatim and do not
invent a new sketch mid-loop. For a `❌ new` blocker card, cite a book only
after reading the governing principle's `**Sources:**` and
`constitution/SOURCES.md` — otherwise omit the citation rather than guess
from memory. A fixed finding has no card: its row is the proof. No praise
for the fixes, no summary of what changed.

## Posting and File mode

**Posted.** A verify of a posted review updates that review in place,
because that is where the round lives: for `SKILL.md`'s rule that posting
happens only when it was asked for, a verify whose earlier review came
from the PR/MR counts as asked. Everything else about it follows
`SKILL.md`'s "Posting to a PR/MR": the confirmation in an interactive
session, the update in place, unfolded code-first cards, the degradation
ladder when posting fails. The body opens with `<!-- punchcard -->`, then
`<!-- punchcard verify <k>/2 sha=<head_sha> base=<base_sha> -->` for this
round, then the credit line, then the render. Posting declined or failed:
the reply adds one line saying the round was not recorded and the PR still
shows the earlier one.

The posted body is what the next round reads, so nothing goes missing from
it. A fixed card collapses into its row, but the cards of every `✅` and
`➖` row go into it whole, unchanged, in one folded block after the open
cards — round 2 re-runs their proofs, and question 3 needs their
invariants:

```markdown
<details><summary>Earlier cards — kept for the next verify</summary>

…the cards, as they were…

</details>
```

**`/punchcard:pr` verifies on its own.** When the PR/MR already carries a
Punchcard review with a verify marker, `/punchcard:pr` runs this file, not
the full review — and stops in one line, per step 2, when nothing moved.
`full` after the target runs the full review instead, which writes `0/2`.

**File mode.** The render goes back over the file the earlier review came
from — a file is updated as a posted review is — unless the caller names an
`--output` path. Whichever file is written gets the marker as its first
line and the folded block of earlier cards, as a posted body does. Probes
for the open findings and the sibling runs go to `<output-stem>-probes/`
next to it, and cleanup runs whole, both under `SKILL.md`'s File mode
rules. The reply is the path, the probes directory if there is one, the verdict line
and the `Next:` line, last.

**In the conversation**, the render is the one above with no hidden line
and no folded block: the earlier cards are already in the conversation.
