# Changelog

## 2.4.0 — 2026-12-27

- **Every principle checked against its books (#48).** The 78 principles and
  the 15 core lines were checked against the text of the 30 books. In eight a
  cited book said otherwise, fourteen listed a book that doesn't say it,
  nineteen missed one that does, and 27 needed nothing.
  - The rules now accept a row lock or a serializable transaction as the
    answer to a race (5.3), two services that each keep their own model of a
    customer (10.5), a price copied onto an order line on purpose (5.1), an
    untouched vendored library (1.4), and a feature deleted together with its
    tests (8.8, 9.2).
  - They are stricter in three places: a wait on a pool, a thread or a queue
    needs a bound inside one process too (6.4), an HTTP or UI type below the
    edge is a finding (3.1), and a value that is tedious to pass in no longer
    excuses a global (3.3).
  - Findings name the right books: duplication now cites *The Pragmatic
    Programmer*, where DRY comes from (1.4).
  - Measured on six merged pull requests with 17 known problems, two reviews
    each: 62% of them found per review against 56% for v2.3.1, which is within
    the noise, and no claim scored as false in either.

## 2.3.1 — 2026-12-25

- **A review never kills your own processes (#75).** `/punchcard` and
  `/punchcard:verify` run the code of a change with your rights, and no rule
  covered a change that kills processes: one verify, probing such a script with
  a made-up process id, killed 75 processes on the machine, desktop apps
  included. Now the call that sends the signal is replaced, or the run is
  fenced so it can reach only what it started (a container, or on macOS the new
  `skills/punchcard/scripts/own-processes.sb`), or the claim is traced by
  reading and marked "not executed". The finders get the rule in their context
  pack.

## 2.3.0 — 2026-12-25

- **Finders no longer build a compiled project (#73).** In Rust, Go, C++, Java
  or Swift the three finders read, and return a probe request where only a run
  can settle a claim. The coordinator sends them out first, builds the project
  once while they read, and runs what decides a finding. Before, three finders
  built the same Rust project side by side and spent nearly half of their time
  waiting. Over ten pairs of reviews of merged pull requests this took 0.69 of
  v2.2.0's time at 1.11 of its price, and found 82% of the known serious
  problems per review against 84%. The whole gain is on Rust, about a third
  less time; Go took the same, and C++, Java and Swift were not measured.
  Python and JavaScript reviews are unchanged.

## 2.2.0 — 2026-12-08

- **Fowler code-first review report format (#70).** Replaced prose-first cards
  and folded `<details><summary>Evidence</summary>` across `/punchcard`,
  `/punchcard:verify`, and `/punchcard:design` with an open code-first spine:
  one sentence of impact with canonical book citations from
  `skills/punchcard/constitution/SOURCES.md`, followed by unfolded
  `🔴 NOW IN PR` (plus `# 💥 Probe:` where executed) and
  `🟢 TARGET SHAPE (sketch)` blocks. Unified severity tags (`🔴 **WRONG SHAPE**`,
  `🟠 **RESHAPE**`, `🟡 **NOTE**`) and summary table headers
  (`# | Severity | Issue | Location`).
- **Bounded interleaved `/punchcard:design` re-reads (`0/2` → `2/2`) and `Next:`
  contract (#71).** Added round-tracked File-mode markers
  (`<!-- punchcard design <round>/2 sha=<head> base=<base> -->`, backward-compatible
  with roundless markers as `0/2`), refusal to overwrite `/punchcard` review
  files, zero-preamble same-SHA and `2/2` hard stops, exact closing English
  `Next:` lines (`Next: proceed.`, `Next: reshape #N, then proceed (<r> of 2
  re-reads left).`, `Next: stop — hand to a human.`), and delta-scoped
  anti-churn re-read guardrails (Q1 preserves `❌ still open` `🔴`/`🟠`
  severities with still-open `🟠` capped at one retry; new `🟠`/`🔴` cards must
  be introduced or worsened by the delta with target sketches scoped to touched
  functions plus at most one helper; added Lens 3 + re-read Q2 platform-seam
  checks for direct `env`/`temp_dir`/`process`/`fs`/`thread`/`clock` calls).
  Added one boundary sentence in `skills/punchcard/VERIFY.md` delegating
  non-breaking fix-delta design costs to `/punchcard:design`'s re-read ahead of
  verify, and updated `commands/design.md`, `README.md`, and `ROADMAP.md` for
  the strictly forward interleaved loop
  (`D 0/2 → /punchcard 0/2 → D 1/2 → verify 1/2 → D 2/2 → verify 2/2`, paired
  with a caller-side monotonic 6-run ceiling).
- **Step 0 empirical fix-delta replay on `merl` & `--plugin-dir` verification
  (#71).** Published 34 cold baseline runs across 17 `merl` review-fix deltas
  from a fixed 26-PR batch (`$16.45`, median `$0.44` / `51.2 s`, `0` `🔴`
  raised, `5` `🟠` across `4/17` deltas, `18` `🟡`, `11` `🟢`, audited
  independently by Gemini 4 Neon XHigh and Claude Opus 5.5 Max: `0/6` graded
  `false-claim`, `2/17` (`11.8%`) deltas / `1/16` (`6.3%`) excluding
  window-edge `#1565` / `3/34` (`8.8%`) single runs / `1/17` (`5.9%`) safe
  unguarded — catching `#1565`'s WASM seam violation that historically broke
  `master` and forced hotfix `#1566`) plus 17 `--plugin-dir` contract smoke and
  guarded re-read runs (`$6.12`, `0/4` guarded vs `2/4` unguarded untouched-code
  churn on `#1629`/`#1607`, `p ≈ 0.43`, and `2/2` on `#1565` removing raw
  `std::env::temp_dir()`/`std::process::id()` from the WASM path) in
  `benchmarks/design-fix-delta-merl-2026-12.md` and
  `benchmarks/design-fix-delta-merl-2026-12/`. Live autonomous fixer loops remain
  unbenchmarked (2-week telemetry check scheduled for 2026-12-21).
- **README & Stage 2B rubric cleanup (#72).** Updated `README.md` example card,
  `## Posting`, and screenshot (`assets/pr-code-first.png`) to match the
  code-first format, and stripped a local filesystem path from
  `benchmarks/design-opus-5-5-2026-12/rubrics/stage2b_rubric.json:4` while
  preserving the original pre-scoring sealed SHA-256 note in the report.

## 2.1.0 — 2026-12-05

- **Standalone architectural review: `/punchcard:design`.** New read-only
  skill (`skills/punchcard-design/SKILL.md`, sibling dependency on
  `skills/punchcard/constitution/`) and command (`commands/design.md`),
  registered in `plugin.json` alongside `punchcard` and `punchcard-brief`.
  Separates architectural judgment from `/punchcard`'s executed regression
  pipeline: audits the PR description's premises and trade-offs across five
  constitution-grounded lenses, reads 1–3 matched constitution chapters in
  full, pins and reads non-HEAD branches/PRs read-only via `git show` /
  `gh api`, applies a five-point design gate, and renders compact cards with
  folded `<details><summary>Evidence</summary>`, canonical principle + classic
  book citations (`CORPUS.md`, zero raw constitution numbers), and a short
  `Alternative` direction. Leaves `skills/punchcard/` untouched.
- **Measured across 131 benchmark runs (120 scored) + 2 real plugin smoke
  runs on Opus 5.5 medium**, with all raw reviews, sealed rubric + SHA-256,
  and 79 scorer/eval JSONs published in
  `benchmarks/design-opus-5-5-2026-12/` (`benchmarks/design-opus-5-5-2026-12.md`).
  All `(G / O)` pairs list Gemini 4 Neon XHigh first, Opus second:
  - **True held-out Stage 2B (v1.2 vs `/code-review`, 6 brand-new Aug–Dec
    2026 PRs, same blinded session, Gemini XHigh + Opus Max):**
    **`9.5 / 21` (45.2%)** against `7.5 / 21` (35.7%) for `/code-review`
    (+9.5 pp; exact agreement 95.2%, κ = 0.904; `5.5/9` against `0/9` on
    `pytest#14881` + `tailscale#22359`, `3/6` against `6/6` on `tokio#8630`).
    Noise `3 / 3` against `19 / 23` (~7× cleaner); false-claim weight
    `0.17 / 0.28` against `0.22 / 0.22`; explicit verdicts `18 / 18` against
    `0 / 18`; median `$0.52` / `66.2 s` against `$0.33` / `76.7 s`.
  - **Same-6-PR format + precision re-run (v1.3, NOT held-out; scored in
    separate bundles with Gemini XHigh + Opus High):** `11.0 / 21` (52.4%;
    on unchanged Gemini XHigh alone, `10/21` vs `9/21` v1.2, noise `0` vs
    `3`), false-claim weight `0.17 / 0.22`, median `$0.50` / `62.4 s`, 548.5
    median words, 34/34 cards with folded `<details>` Evidence, 33/34 exact
    book-source matches.
  - **In-sample Track B dev (v1.0/v1.1) & unseen Track A (v1.2):** `14.5/30`
    (v1.0) and `13.5/30` (v1.1) on in-sample Track B dev vs `11.5/30`
    `/code-review` and `9.0/30` B0; on unseen Track A (v1.2), design recall
    `9.0/27` (equal to bare Opus 5.5, below `/code-review` `14.5/27` and B0
    `17.0/35`, 6/9 unanimous zeros), false-claim weight `0.22 / 0.22` (3×–4×
    cleaner than `/code-review`, 2.2× worse than B0's `0.10`), 0 noise.
  - **Shortfalls, smoke tests, and open limits on the record:** Every stage
    missed at least one strict pre-registered gate (full gate table in the
    report); **0 fake `🔴`** across all 120 scored runs (11 additional runs
    were unscored) and **0 / 30 `🔴`** on scored controls, but merged control
    `uv#23528` received `🟠 Reshape` (`2/3` v1.2, `3/3` v1.3 — 0 false
    claims, 12/12 `defensible` on real cross-crate duplication); `v1.3` has
    0 Track A/B runs. Two real `--plugin-dir` smoke runs verified
    `commands/design.md`, non-HEAD `git show` acquisition, and `--output`
    File mode cleanly (`0` dirty, `0` worktrees, `0` subagents), while
    showing that a raw local diff without a PR description missed
    `vitest#11440`. Live autonomous fixer loops remain unbenchmarked.

## 2.0.0 — 2026-12-03

- **Verify, bounded.** `/punchcard:verify` is the look after the fixes,
  in `skills/punchcard/VERIFY.md`. Three questions and no others: was
  each finding fixed (the earlier proof re-run at `HEAD`, plus one sibling
  input per fixed blocker, so a guard keyed to the reported input stays
  open), did a fix break something (Passes 1 and 2 over the fix delta
  only), is a fix fighting its mechanism (`🔴 Wrong shape. Stop patching
  <X>.`, never another patch). No new cards on code the full review
  already read. Two rounds, counted in a hidden marker stored with the
  review, then a human decides; every render ends on a `Next:` line an
  agent can act on. `/punchcard:pr` on a PR that already carries a
  Punchcard review now verifies instead of reviewing again; `full` after
  the target forces the full review. Replayed on three real fix rounds
  from merl#265: all three verdicts as expected, $1.36–$1.78 a run
  ([#66](https://github.com/Maksim-Burtsev/punchcard/pull/66)).
- **Scratch directories that survive a crash.** Each review's scratch
  directory carries an owner marker, and the next review in the same
  repository sweeps what a dead one left; a live owner is never touched.
  Each tree builds into its own `target/`, cloned copy-on-write only
  within one volume. `skills/punchcard/scripts/scratch.sh` does sweep,
  init, seed and cleanup; `scripts/test_scratch_cleanup.py` is the
  kill-test, 6/6
  ([#61](https://github.com/Maksim-Burtsev/punchcard/pull/61)).
- **Evidence folded in posted reviews.** On GitHub and GitLab each card's
  evidence sits inside a collapsed `<details>`, so the PR timeline reads
  as verdict, table and Fix lines. Nothing is cut; the terminal render is
  unchanged ([#59](https://github.com/Maksim-Burtsev/punchcard/pull/59)).
- **The brief stands alone.** `skills/punchcard/BRIEF.md` moved to
  `skills/punchcard-brief/SKILL.md`, with its three principles inlined, so
  `npx skills add` and Gemini CLI find it as a skill of its own; copy that
  directory if you installed by hand. A `gemini-extension.json` at the
  root ([#58](https://github.com/Maksim-Burtsev/punchcard/pull/58)).
- **File mode, sterile Fix lines, one missing-tests table.** `--output
  <path>` writes the review to a file, with the probes that proved
  surviving findings copied to `<stem>-probes/` for the fixer. A Fix line
  names a call or signature only when it was run over the real code. Missing
  test cases merge into one `Case | Input | Expected` card, filed last
  ([#60](https://github.com/Maksim-Burtsev/punchcard/pull/60)).
- **`/punchcard:pr` says where the skill is.** In 13 of 16 measured
  reviews the agent found no method in the command's text and searched
  the disk for `SKILL.md`
  ([#50](https://github.com/Maksim-Burtsev/punchcard/pull/50)).
- **Measured on Opus 5.5, 300 cold runs**
  (`benchmarks/v2.0-opus-5-5-2026-12.md`,
  [#68](https://github.com/Maksim-Burtsev/punchcard/pull/68)), scored
  blind by Gemini 4 Neon XHigh and Claude Opus 5.5 Max. On regression
  PRs: 27/27 blockers against 16/21 for bare Opus 5.5 and `/code-review`,
  false-claim weight 0.10 against 0.61–0.83 for `/code-review`, a verdict
  in 21 of 21 runs, at a median $0.56 inline and $2.26 fanned out against
  $0.20–$0.36. On agent-authored PRs that maintainers rejected,
  `/code-review` came out slightly ahead on recall — 14/21 blockers and
  11.5/30 design against 13/21 and 9.0/30 — at 2.2–2.4× the false-claim
  weight and no verdict in 24 runs; both scored 0 on five of the
  maintainers' deepest objections. The shipped commit re-run 20 times
  (12/12 Track A blockers, 9/14 Track B) and the same `SKILL.md` smoked
  on Gemini 4 Neon Medium (12/18 blockers, no false claims).
- **Five candidates measured and not shipped**
  ([#67](https://github.com/Maksim-Burtsev/punchcard/pull/67) ships the
  baseline they lost to): a constitution `INDEX.md` router (+17.7% cost,
  lost a zod key), deterministic static leads (fewer blockers on both
  tracks), a conditional fourth design finder (+41.9% / +28.7% cost, the
  one timeout crash), a clean finder subagent (failed the Track B blocker
  gate, 11/21), and a prompt edit against deferring to the PR description
  (missed every key it was aimed at). The numbers are in the README's
  "Built, measured, rejected".
- **The README says what the Opus 5.5 numbers support.** Install moved to
  the top; the cost claims from Sonnet 5 are gone, because on Opus 5.5
  Punchcard costs more than `/code-review`; Track B is reported with what
  `/code-review` did better.

## 1.5.2 — 2026-10-19

- **Your working tree is left alone.** The review prepares the
  comparison once: `main` and the change checked out as worktrees in a
  scratch directory, the one-test command found once, one context pack
  every pass starts from. No pass stashes, checks out, reverts or runs
  anything in your checkout any more — 1.5.1 edited files in it and
  restored them with `git checkout --` in one of four measured runs,
  which deletes uncommitted edits. Speed and cost unchanged
  (`benchmarks/stability-2026-08.md`, "Prepare once").

## 1.5.1 — 2026-10-01

- **A posted review names where it came from.** A small line under the
  marker, above the verdict: *Design review by Punchcard*, linking the
  repo. Same on GitLab notes.
- **A review updated in place keeps its text.** The call that rewrites
  the review passed `-f body=@review.md`, and `gh api -f` sends its value
  as it is: the review's body became the literal `@review.md`. `-F` reads
  the file.

## 1.5.0 — 2026-09-02

- **The brief, road-testing.** `/punchcard:brief <url|branch>` is the
  orientation before the review: what the change claims, an ASCII
  before/after map of the flow it changed, a before/after table of what
  holds now, the hunks where behavior is chosen, copied at their real
  lines. No findings — the mirror of the review's ban on summaries. The
  same reviewer, reading from the same shelf, three principles loaded
  instead of 78. Measured on Sonnet 5, 38 cold runs on twelve PRs in two
  rounds, with what still fails written down next to what holds — a stray
  sentence before the header on about a third of one-shot replies, comment
  lines elided from long hunks (`benchmarks/brief-2026-09.md`). The format
  is expected to move as it gets used.

## 1.4.0 — 2026-08-25

- **Measured three ways on Sonnet 5, on unseen PRs.** Five PRs — three
  from repositories no Punchcard benchmark had touched — by the bare
  model, Punchcard, and `/code-review`: four cold runs each, 60 in all,
  with determinism and token cost captured for every condition for the
  first time. Punchcard was the only condition to catch the campaign's
  deepest blocker (zod#6461's emitted JSON Schema accepting objects the
  parser rejects — verified by execution), the only one with zero
  disproven claims in 20 runs, and the only one with a verdict every
  time, at a median cost in the bare prompt's bracket. Also on the
  record: recall parity, tail instability for everyone, two 🟢 verdicts
  that missed that same zod blocker, and the death of the noise gap on
  Sonnet (`benchmarks/three-way-sonnet-2026-08.md`).
- **The README sells what the numbers support.** The hero claim now
  cites the three-way benchmark instead of the Opus-era comparison, what
  the doyen reads is a list rather than a sentence, the research question
  behind the corpus is stated out loud, and a "Built, measured, rejected"
  record shows the features that didn't survive their own numbers. The
  zod catch — the real card, word for word, in `assets/zod-catch.md` —
  is linked where it belongs, one clause in "Punchcard and friends".

## 1.3.0 — 2026-08-25

- **Adaptive depth.** A triage at the top of the search: a diff that is
  both small (~under 100 changed lines) and shallow — one concern, no
  rewired control flow — runs the three passes inline, in sequence, with
  no subagent fan-out; complexity overrides size, a mechanical sweep
  qualifies only while it stays small, and escalation is one-way with
  nothing discarded. Measured twice: on planted-flaw fixtures (every
  planted key in all eight keyed runs, zero noise in eleven, 1–3 minutes
  and ~50–70k tokens against 4–6 minutes and ~195k for the fanned-out
  baseline in the same harness), and on the real-PR rubric against
  `/code-review` and the bare model three ways. The flask boundary case
  — 86 lines of rerouted dispatch, one run inline missing a blocker the
  escalated run then took in full — is what put the shallowness test
  and "when in doubt, fan out" into the rule
  (`benchmarks/stability-2026-08.md`, "adaptive depth" and "three ways").

## 1.2.0 — 2026-08-24

- **The wait is working time.** While the three finders search, the judge
  reads the intent, routes the diff and loads its chapters; judging
  starts when the last finder returns. And pass 3 probes instead of
  running suites: named tests, at most three executions, the deciding
  revert-and-run left to the judge. Measured: flask median 6:56 (was
  8–13 min), requests 5:04, the clean control 4:14 with zero judge
  re-runs; every stable key intact, noise zero
  (`benchmarks/stability-2026-08.md`, "the judge prepares").

## 1.1.0 — 2026-08

- **Installs in any agent harness.** Punchcard follows the Agent Skills
  standard: `npx skills add Maksim-Burtsev/punchcard` puts it into every
  harness on the machine, and the constitution now ships inside the skill
  directory instead of at the plugin root, so a copied skill still has its
  78 principles. A root `plugin.json` covers the harnesses that install
  plugins; harnesses without slash commands post a review by saying `post`
  next to the target.
- **The demo replays 2.9× faster, and shows the whole review.** 25.8 s down
  to 9.0 s, streamed line by line: the verdict and readout, the summary
  table, then all three finding cards. The VHS tape that renders it
  (`assets/demo.tape`), the review exactly as the skill rendered it
  (`assets/demo-review.md`) and the screen text it streams
  (`assets/demo-screen.txt`) are in the repository.
- **The corpus gets a face.** ISBNs for all 30 books in `CORPUS.md`, a
  cover collage in `assets/corpus.png` built by `scripts/covers.py`, and a
  README that traces one book → principle → benchmark finding.
- **No double work.** The three search passes bring back what they
  executed; the judge re-runs only what decides a verdict and reads the
  constitution once. Finders on a cheaper model were measured and
  rejected — they lost a blocker that had never been missed. Measured in
  `benchmarks/stability-2026-08.md`, "Faster".

## 1.0.0 — 2026-08

The first release. Everything below was built and measured in the open;
each line links to the pull request that landed it.

- **A constitution, not a mood.** 30 classic books distilled into 349
  principles ([#2](https://github.com/Maksim-Burtsev/punchcard/pull/2)),
  clustered into 11 themes with 15 decided conflicts between schools
  ([#3](https://github.com/Maksim-Burtsev/punchcard/pull/3)), and
  synthesized into 78 numbered principles wired into the skill with
  per-diff chapter routing
  ([#4](https://github.com/Maksim-Burtsev/punchcard/pull/4)).
- **Calibrated on real PRs.** Six open-source pull requests, every claim
  checked by execution; four systematic faults fixed and re-verified,
  and the first clean "Ship it."
  ([#5](https://github.com/Maksim-Burtsev/punchcard/pull/5)).
- **Output format v3.** A four-status verdict ladder with a one-sentence
  readout, a summary table, real-code evidence cards with the language's
  own comment markers, a Fix that is direction and never a patch, and a
  "Ship it." that is a verified checklist
  ([#7](https://github.com/Maksim-Burtsev/punchcard/pull/7)).
- **Stability measured.** Ten cold runs across two PRs: every
  blocker-class finding at 5/5, zero noise; a mechanical enumeration
  step was tested and rejected because it reallocated the finding cap
  rather than widening it
  ([#8](https://github.com/Maksim-Burtsev/punchcard/pull/8)).
- **`/punchcard:pr`.** Review a GitHub PR or GitLab MR and post one
  coherent review into it — updated in place on re-runs, rendered in the
  reply with one line of explanation when posting is not possible
  ([#10](https://github.com/Maksim-Burtsev/punchcard/pull/10)).
- **No auto mode.** A Stop hook was built, measured against real work,
  and removed: no automatic trigger fits, and a line in `AGENTS.md` does
  the job exactly
  ([#6](https://github.com/Maksim-Burtsev/punchcard/pull/6),
  [#13](https://github.com/Maksim-Burtsev/punchcard/pull/13)).
- **Beyond Python.** Cold runs on Go and JavaScript PRs, every claim
  demonstrated by running both trees
  ([#14](https://github.com/Maksim-Burtsev/punchcard/pull/14)).
- **No finding count.** Scope is the only limit and everything that
  passes the gate is rendered; search follows every changed value to its
  last consumer, inside the repository and out. Measured: the blocker a
  full card set used to crowd out is back at 5/5, zero noise, a third
  fewer tokens — and two classes written down as still uncovered
  ([#17](https://github.com/Maksim-Burtsev/punchcard/pull/19)).
- **The coverage tail.** A behavior change no test exercises is a
  finding and needs no runtime demonstration — the evidence is the named
  missing case. Measured: the requests escape-branch finding back at
  3/3, a coverage card on every flask run, zero noise
  ([#20](https://github.com/Maksim-Burtsev/punchcard/pull/20)).
- **Three independent search passes.** The one class the reviewer kept
  missing — a consequence that terminates inside a dependency — resisted
  three prose edits. Reading Claude Code's built-in `/code-review` showed
  why: it searches from several independent angles and one of them asks
  what every removed line used to guarantee. Search is now three finder
  passes in separate contexts, judged in one; the class went from 1 in 11
  to 3/3, the clean control stayed clean, at about 1.7× the tokens
  ([#21](https://github.com/Maksim-Burtsev/punchcard/pull/21)).
- **With and without.** The same four PRs reviewed by the bare model,
  by Punchcard, and by Claude Code's built-in `/code-review`, three cold
  runs each, matched by mechanism — so the trade can be made with numbers
  ([#15](https://github.com/Maksim-Burtsev/punchcard/pull/15)).
