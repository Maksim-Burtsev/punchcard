<p align="center">
  <img src="assets/banner-card.png" alt="Punchcard — reviewing code since it came on cardboard" width="720">
</p>

<p align="center"><em>"There are two ways of constructing a software design: one way is to make it so simple that there are obviously no deficiencies, and the other way is to make it so complicated that there are no obvious deficiencies."</em><br>— C. A. R. Hoare, Turing Award lecture, 1980</p>

<p align="center">
  <a href="https://github.com/Maksim-Burtsev/punchcard/releases"><img src="https://img.shields.io/github/v/release/Maksim-Burtsev/punchcard?display_name=release&label=release&color=2ea44f" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-blue" alt="MIT license"></a>
  <a href="https://github.com/Maksim-Burtsev/punchcard#install"><img src="https://img.shields.io/badge/install-npx%20skills%20add-8A2BE2" alt="Install with npx skills add"></a>
</p>

<p align="center">Architecture-level code review <strong>for any coding agent</strong>.<br>
Three independent regression passes with executed proofs, plus a dedicated read-only design review grounded in thirty classic books.<br><br>
<strong>Measured against Claude Code's <code>/code-review</code> on Opus 5.5, scored blind by Gemini 4 Neon XHigh and Claude Opus 5.5 Max: on regression PRs, <code>/punchcard</code> caught every blocker (27/27 against 16/21) at a sixth to an eighth of the false-claim weight; on six brand-new held-out architecture PRs, <code>/punchcard:design</code> beat <code>/code-review</code> 9.5/21 against 7.5/21 with ~7× less noise and zero fake blockers across 120 scored runs, while still missing its strictest pre-registered precision and control bars. <a href="benchmarks/v2.0-opus-5-5-2026-12.md">v2.0 numbers</a> · <a href="benchmarks/design-opus-5-5-2026-12.md">Design review numbers</a>.</strong></p>

---

Point Punchcard at a working tree, a branch or a pull request and he reads
it the way the veteran who started on punch cards does: module boundaries,
dependency direction, the data model, the error paths, the cost of the next
change. Back comes the same review every time — one verdict, a summary
table, one card per finding, every claim shown on the code — inside
whatever coding agent you already work in.

Two jobs, two commands: **`/punchcard`** proves regressions by running `main`
and the change side by side, and **`/punchcard:design`** audits architectural
shape read-only through 38 questions from the books before the code ever reaches
the regression pass ([Measured](#measured)).

## Install

```
npx skills add Maksim-Burtsev/punchcard
```

Any agent: this installs all three skills — the review, the design review,
and the brief — into every harness it finds on the machine. Everything below
installs the same skills by hand.

<details>
<summary><strong>Claude Code</strong> — as a plugin, with <code>/punchcard</code>, <code>/punchcard:design</code>, <code>/punchcard:pr</code>, <code>/punchcard:verify</code> and <code>/punchcard:brief</code></summary>

```
/plugin marketplace add Maksim-Burtsev/punchcard
/plugin install punchcard@punchcard   # plugin@marketplace
```

Or load it for one session without installing:

```
claude --plugin-dir path/to/punchcard
```

</details>

<details>
<summary><strong>Gemini CLI</strong></summary>

```
npx skills add Maksim-Burtsev/punchcard -a gemini-cli
```

The repository root carries a `gemini-extension.json`, so it also installs
as an extension:

```
gemini extensions install https://github.com/Maksim-Burtsev/punchcard
```

</details>

<details>
<summary><strong>Codex · Cursor · Copilot · OpenCode · Amp · Zed · Cline · Pi</strong></summary>

```
npx skills add Maksim-Burtsev/punchcard -a codex     # or cursor, copilot, …
```

Or drop them in by hand — copy the skill directories together (`punchcard-design` reads `../punchcard/constitution/` beside it):

```
cp -r skills/punchcard skills/punchcard-design skills/punchcard-brief .agents/skills/
```

Invoke it as `$punchcard <target>` in Codex, `/punchcard <target>`
elsewhere; add the word `post` next to the target to have the review posted
into the PR/MR.

</details>

<details>
<summary><strong>Kiro · Windsurf · Goose · Droid · Hermes · Junie</strong></summary>

```
npx skills add Maksim-Burtsev/punchcard -a <agent>
```

</details>

<details>
<summary><strong>Aider</strong></summary>

```
/read-only skills/punchcard/SKILL.md
/read-only skills/punchcard-design/SKILL.md   # read-only architectural review (needs skills/punchcard/constitution/)
```

</details>

<details>
<summary><strong>In CI</strong> — GitHub Actions and GitLab CI</summary>

A fresh runner has nothing installed, so load Punchcard explicitly from a
checkout of this repository — below with `--plugin-dir`, in another harness
with whatever it reads skills from.

GitHub Actions, review every PR ([claude-code-action](https://github.com/anthropics/claude-code-action)):

```yaml
permissions:
  pull-requests: write   # note: fork PRs get a read-only token
steps:
  - uses: actions/checkout@v4
  - uses: actions/checkout@v4
    with:
      repository: Maksim-Burtsev/punchcard
      path: .punchcard
  - uses: anthropics/claude-code-action@v1
    with:
      anthropic_api_key: ${{ secrets.ANTHROPIC_API_KEY }}
      prompt: "/punchcard:pr ${{ github.event.pull_request.html_url }}"
      claude_args: '--plugin-dir ./.punchcard --allowedTools "Bash(gh:*),Bash(git:*),Read,Grep,Glob"'
```

GitLab CI:

```yaml
punchcard:
  script:
    - git clone --depth 1 https://github.com/Maksim-Burtsev/punchcard /tmp/punchcard
    - claude -p "/punchcard:pr $CI_MERGE_REQUEST_IID" \
        --plugin-dir /tmp/punchcard \
        --allowedTools "Bash(glab:*),Bash(git:*),Read,Grep,Glob"
  variables:
    GITLAB_TOKEN: $CI_JOB_TOKEN
```

</details>

## What he read

<p align="center">
  <img src="assets/corpus.png" alt="The thirty books of the corpus: cover collage, five shelves, in the order they are listed in CORPUS.md" width="100%">
</p>

Distilled from thirty classic books on five shelves, no others: 349
principles, then the 78 that decide a review. Every finding cites one, so he argues from
the canon, never from mood. Underneath the persona is a research question
asked in the open — what does a reviewer become when a specialist
bookshelf is condensed into one decided list of practices? — and the
benchmarks below are its measured answer so far.

- **I. The engineering canon** — Ousterhout, McConnell, Thomas & Hunt, Kernighan & Pike, Fowler, Feathers, Farley, Winters, Seemann, Hermans, Martin, the Gang of Four
- **II. Local design and responsibilities** — Beck, Wirfs-Brock & McKean, Evans, Fowler, Martin, Fairbanks
- **III. Architecture, change, technical debt** — Richards & Ford, Ford & Sadalage & Dehghani, Parsons & Kua, Tornhill, Spinellis
- **IV. Tests as proof of behavior** — Beck, Freeman & Pryce, Khorikov
- **V. Data, production, reliability, security** — Kleppmann, Nygard, Adkins et al., Johnsson & Deogun & Sawano

The shelf with ISBNs is [`CORPUS.md`](CORPUS.md); the distillations are in
[`corpus/distillates/`](corpus/distillates/), the decided forks in
[`corpus/conflicts.md`](corpus/conflicts.md), the constitution itself in
[`skills/punchcard/constitution/`](skills/punchcard/constitution/).

<details>
<summary><strong>One trace: book → principle → verdict</strong></summary>

Principle **1.4**, "Treat duplicated knowledge as a defect on sight", closes
with the line that makes it accountable:

```
**Sources:** (01, 02, 05, 13, 14, 18; F3)
```

That is Ousterhout, McConnell, Fowler's *Refactoring*, Beck's
*Implementation Patterns*, Wirfs-Brock & McKean and Fairbanks, plus fork
**F3** — "What makes duplication a finding" — where their disagreement was
decided rather than averaged.

On psf/requests#7520 that principle is finding #2 in the demo below: the
quoted-string scanner now exists twice, so the blocker in #1 has to be fixed
twice. The [stability benchmark](benchmarks/stability-2026-08.md) records it as
*quote rule duplicated*, **5/5** cold runs.

</details>

## How it reviews

Search and judgement are different jobs, so they run in different places.
First the comparison is prepared once: `main` and the PR checked out as
worktrees in a scratch directory, the environment found and checked in
each, and one short context pack every pass starts from. Your working
tree is read-only throughout — nothing stashed, checked out or reverted
in it — and the worktrees are removed when the review ends; a review
killed halfway leaves its scratch directory to be swept by the next one in
the same repository. Then three
finders read the same diff independently and return candidates, not
findings:

| Pass | Reads the diff as | Returns |
|---|---|---|
| 1 | every changed value, traced to its last consumer — inside the repository and inside the packages it calls | where the value lands wrong |
| 2 | every guarantee a deleted line used to make | the place the new code makes it again, or doesn't |
| 3 | every changed behavior | the test that goes red when it is reverted, or the missing case |

One judge then holds the candidates against the constitution, runs `main`
and the PR on the input that matters, and renders what survives: verdict,
summary table, one card per finding.

A small, single-concern diff skips the fan-out entirely: the reviewer runs
the same three passes itself, in sequence — same readings, same rules, a
fraction of the cost. The full three-finder pipeline runs when the diff is
large, or small but deep — rewired control flow, behavior moved between
layers, tests edited alongside a semantic change. Where the harness has no
subagents, the three passes run one after another in the same session —
the same review, only slower. On Opus 5.5 the median review cost $0.56
inline and $2.26 fanned out.

## See it

<p align="center">
  <img src="assets/demo.gif" alt="Punchcard in Claude Code on psf/requests#7520: three finders and a judge run, then the verdict, the summary table and three finding cards — the regression run through main and the PR, the duplicated scanner side by side, the branches no test covers" width="880">
</p>

> A real review of [psf/requests#7520](https://github.com/psf/requests/pull/7520) — [the full text](assets/demo-review.md), as the skill rendered it in the earlier prose-and-Fix format.

## The verdicts

| Verdict | Meaning |
|---|---|
| 🟢 **Ship it.** | Nothing passed the gate. Merge, and here is what was verified. |
| 🟡 **Ship with care.** | Mergeable as is; the findings are worth closing, ideally in this PR. |
| 🟠 **Ship after #1…#N.** | The numbered findings are mandatory before merge; the rest can follow. |
| 🔴 **Wrong shape. Talk before more code.** | The design doesn't fit the problem. Stop. |

The verdict is followed by one sentence saying what to do right now, then a
summary table, then the findings. A finding looks like this:

---

### 🔴 2 · Charge failures vanish silently

Swallowing the charge exception lets `submit_order` mark a declined order paid, so nobody learns until month-end reconciliation (*John Ousterhout, A Philosophy of Software Design · Steve McConnell, Code Complete*):

```python
# 🔴 NOW IN PR — billing/api.py:48 (submit_order)
try:
    charge(order.total)
except Exception:
    pass                      # ← declined card looks identical to a paid one
order.status = "paid"         # ← runs unconditionally after the swallowed error
# 💥 Probe: submit_order(Order(card="declined")).status == "paid" (main: CardDeclined)
```

```python
# 🟢 TARGET SHAPE (sketch) — propagate charge errors (order stays unpaid); valid path unchanged:
charge(order.total)           # 🟢 must propagate charge failure to caller
order.status = "paid"         # 🟢 keeps marking order paid after valid charge
```

---

## Use

```
/punchcard                  # review working tree, or current branch vs default
/punchcard main..feature    # review a range
/punchcard <MR/PR url>      # review a PR/MR, render in the conversation
/punchcard:design <url|branch>  # read-only architectural review grounded in the 30 books
/punchcard:design --output design-review.md  # file mode for autonomous pipelines
/punchcard:pr <url|number>  # review a PR/MR and post the review into it
/punchcard --output review.md   # write the review to a file, repro probes next to it
/punchcard:verify <url|branch>  # after the fixes: were they fixed, did they break anything
/punchcard:verify --review review.md   # the same against a review written to a file
/punchcard:brief <url|branch>   # orient before reviewing: claim, map, invariants, the hunks
/punchcard:brief                 # the same for the current branch against the default branch
```

The slash form is how Claude Code names a skill. Codex spells it
`$punchcard <target>`, and every other harness has its own way in — asking for
a Punchcard review of the target in plain words works everywhere. Where there
is no `:pr` command, put the word `post` next to the target instead.

**File mode.** `--output <path>` writes the review to that file instead of
the reply: no posting, no prompt. Every small script or input that proved a
surviving finding is copied to `<stem>-probes/` next to it (`review.md` →
`review-probes/`), each naming its finding, the sha it ran against and the
command that runs it — so the agent that fixes the finding runs the same
proof. The worktrees and build outputs are still removed.

**Verify.** `/punchcard:verify` is the look after the fixes, and a different
job from a full review. It answers three questions: was each finding fixed
(the review's proof re-run at the new `HEAD`, plus one sibling input per
fixed blocker, so a guard keyed to the reported input stays open); did a
fix break something (two passes over the fix delta only); is a fix fighting its
mechanism (a new blocker that breaks an earlier finding's invariant gets
`🔴 Wrong shape. Stop patching <X>.`, not another patch). Code the full
review already read gets no new cards. Two rounds at most, counted in a
hidden line stored with the review, so the next round can run in another
session or another agent. Every verify ends on one of three lines:
`Next: merge.`, `Next: fix #N, then verify (1 of 2 left).`, or
`Next: stop — hand to a human.`

**Design review.** `/punchcard:design` is the read-only architectural pass that
runs ahead of `/punchcard` and `/punchcard:verify` (no worktrees, no builds, no
test runs, no subagents). It settles the whole first: what is wrong today, which
line produces it, who gets less than before, and what the smallest change would
be. Then it answers a sheet of 38 questions taken from the constitution
([`QUESTIONS.md`](skills/punchcard-design/QUESTIONS.md)): does the change live
where it should, is each new piece worth having, what does it cost later. Every
question gets a `path:line` or a reason why it does not apply. It then opens the
principle behind each candidate and tests it against that principle's *Unless*
and a five-point design gate. Each surviving card uses the open code-first layout
(`🔴 NOW IN PR` → `🟢 TARGET SHAPE (sketch)`) with canonical book citations
from `constitution/SOURCES.md` and ends on a machine-readable `Next:` line. In
File mode (`--output <path>` / `--review <path>`), a hidden marker
`<!-- punchcard design <k>/2 sha=<head> base=<base> -->` bounds committed-branch
runs to one full read (`0/2`) plus at most two re-reads (`1/2`, `2/2`; delta-only
unless history fell back, stopping on an unchanged commit unless `full` or
uncommitted `working-tree` is passed), pairing one-to-one with `/punchcard` and
its two verify rounds so bug-fix commits get checked for design rot before the
next verify without ping-ponging. Median cost of a full read with the question
sheet on Opus 5.6 medium: ~$0.84 in ~77 s (12 runs on six pull requests; v2.2.0's
five lenses on the same six: ~$0.74 in ~58 s). Re-reads were measured with the
lenses on Opus 5.5 medium: ~$0.43 in ~42 s across 8 guarded runs.

<details>
<summary><strong>The brief</strong> — an orientation before the review, still being road-tested</summary>

`/punchcard:brief` answers the other question a reviewer has: not what is
wrong with a change, but what it is. A diff is the delta of the text; the
reviewer needs the delta of the behavior. Four sections, always in this
order — **The claim** (what the description promises, and its class),
**The map** (a before/after drawing of the flow that changed, in plain
ASCII, every node a name from the code), **The invariants** (a before/after
table of what holds now), **The decision** (the hunks where behavior is
chosen, copied from the diff at their real lines). No findings and no
verdict: that is `/punchcard`'s job, and the brief is what to read before it.

The same reviewer and the same shelf. From it the brief takes:

- **Code Reading** (Spinellis): name the pattern the code already follows
  and read the change against it; a description is an unverified claim, the
  code wins; rebuild the model first, then the details.
- **The Programmer's Brain** (Hermans): plan knowledge, not code narration;
  the caption sits on the code, never a page away from it.
- **A Philosophy of Software Design** (Ousterhout), **Software Design
  X-Rays** (Tornhill), **Refactoring** (Fowler), **Building Evolutionary
  Architectures** (Parsons & Kua): where the diff landed is evidence about
  the boundaries, and that is the altitude the map is drawn at.
- **Just Enough Software Architecture** (Fairbanks), **Modern Software
  Engineering** (Farley), **Software Engineering at Google** (Winters),
  **Code That Fits in Your Head** (Seemann): classify the claim before
  pricing the evidence that would close it.

Two renders exactly as the skill produced them, a one-line change and a
six-hundred-line feature: [assets/demo-brief.md](assets/demo-brief.md). The
measurement, with what still fails on the record:
[benchmarks/brief-2026-09.md](benchmarks/brief-2026-09.md).

</details>


## Posting

Posting puts one PR review on GitHub or one MR note on GitLab, with in-repo
locations permalinked to the reviewed sha. Each finding's code blocks stay
unfolded in the posted body, so the review reads as verdict, summary table, real
code, and target shape without clicking; inside a card, only optional overflow
(5+ extra call sites or a verbose probe log) folds into `<details>`. Re-run
`/punchcard:pr` after a push and it verifies the fixes against the posted review
and updates it in place (archiving earlier cards in one folded block for the
next verify) — one entry per PR, for the life of the PR; `full` after the target
forces a full review instead. No access to post? The review is rendered in the
reply, with the reason.

<p align="center">
  <img src="assets/pr-code-first.png" alt="Example Punchcard PR review rendered in GitHub Flavored Markdown: verdict 'Ship after #1', a two-row summary table with permalinked locations, and two unfolded code-first cards — card 1 (blocker) with 🔴 NOW IN PR, executed main-vs-PR pycon probe, and 🟢 TARGET SHAPE (sketch), and card 2 (design) with both duplicated code segments and target sketch" width="720">
</p>

## Measured

Nothing on this page is a vibe: seven benchmark reports, more than 620 cold
runs on real pull requests, with raw reviews, rubrics and scorer outputs
published in the repository. On the six PR-rubric benchmarks, every review is
matched by mechanism against a list of defects fixed before the runs, and the
claims a number rests on are re-executed against the code — the reviewer's own
included (in v2.0 and held-out v2.1, blind and twice, by Gemini 4 Neon XHigh
and Claude Opus 5.5 Max; the v1.3 same-suite format re-run used Opus 5.5 High +
Gemini 4 Neon XHigh). On the `merl` fix-delta replay, all `🟠` cards were
audited independently by both models against the real source commits (no
pre-fixed defect rubric; `🟡` runs were not individually audited).

| Report | What it shows | Headline number |
|---|---|---|
| [`/punchcard:design` fix-delta replay (`merl`)](benchmarks/design-fix-delta-merl-2026-12.md) | 34 cold baseline runs across 17 `merl` review-fix deltas (all `🟠` cards audited independently by Gemini 4 Neon XHigh and Claude Opus 5.5 Max) + 17 `--plugin-dir` contract smoke and guarded re-read runs | **2/17 (`11.8%`)** deltas (**1/16 = `6.3%`** excluding window-edge `#1565`; **3/34 = `8.8%`** single runs), `0` `🔴` raised, `0/6` graded false-claim; on the 4 `🟠` deltas, guarded re-reads gave `0/4` vs `2/4` unguarded churn (`p ≈ 0.43`) and `2/2` on `#1565` (`$0.43` / `42 s`) |
| [`/punchcard:design` on Opus 5.5](benchmarks/design-opus-5-5-2026-12.md) | 131 benchmark runs (120 scored) + 2 plugin smoke runs across in-sample Track B dev, unseen Track A, and 6 brand-new Aug–Dec 2026 held-out PRs (Stage 2B, zero repo overlap) against `/code-review`, with all raw data published | True held-out Stage 2B (v1.2): **9.5/21 (45.2%)** vs **7.5/21 (35.7%)**, ~7× less noise, `$0.52` / `66 s`; 0 fake `🔴` in 120 scored runs; missed strict pre-registered gates (see report) |
| [v2.0 on Opus 5.5](benchmarks/v2.0-opus-5-5-2026-12.md) | 300 cold runs at medium effort: regression PRs (Track A) and maintainer-rejected agent-authored design PRs (Track B) against bare Opus 5.5 and `/code-review`, five candidate changes measured and rejected, the shipped commit re-run, a Gemini 4 Neon smoke | 27/27 Track A blockers against 16/21; on Track B, `/code-review` slightly ahead on recall at 2.2–2.4× the false-claim weight |
| [Calibration](benchmarks/calibration-2026-08.md) | six PRs, four systematic faults found in the reviewer and fixed | the first clean "Ship it." |
| [Stability](benchmarks/stability-2026-08.md) | cold runs on two PRs plus a clean control, every edit measured before it stayed; Go, JS, Rust and Java smoke runs | every blocker-class finding stable, zero noise, the dependency-deep miss taken 3/3 |
| [With and without](benchmarks/with-without-2026-08.md) | the same four PRs by the bare model, by Punchcard, and by `/code-review`, three cold runs each, on Opus | zero below-altitude noise against 2.3 nit sections per bare review, reviews 37% shorter |
| [Three ways on Sonnet 5](benchmarks/three-way-sonnet-2026-08.md) | five PRs — three from repos no benchmark ever touched — by the bare model, Punchcard, and `/code-review`, with determinism and tokens measured for every condition | the most blockers reported, the deepest one caught by Punchcard alone, zero disproven claims, a verdict every time, median cost at bare-prompt level (Sonnet 5, August 2026) |

### v2.0, in short

All on `claude-opus-5-5` at `--effort medium`, the default. Pairs like
`0.61 / 0.83` are the two scorers, Gemini first.

**Track A — regressions, on PRs whose toolchains run.** 123 cold runs,
the rejected candidates below included; scorer agreement 98.5% (κ = 0.968).
In the three-way comparison Punchcard ran 21 reviews and each baseline 18,
so the denominators differ.

| | Punchcard | bare Opus 5.5 | `/code-review` |
|---|---:|---:|---:|
| Blocker recall | **27 / 27 (100.0%)** | 16 / 21 (76.2%) | 16 / 21 (76.2%) |
| Design recall | 17 / 35 (48.6%) | 9 / 27 (33.3%) | **14.5 / 27 (53.7%)** |
| Coverage recall | **9 / 14 (64.3%)** | 2.5 / 12 (20.8%) | 4 / 12 (33.3%) |
| False-claim weight per run | **0.10 / 0.10** | 0.28 / 0.28 | 0.61 / 0.83 |
| Fake blockers | **0 / 0** | 0 / 0 | 2 / 5 |
| Explicit verdict | **21 / 21** | 0–3 / 18 | 0–2 / 18 |
| Noise sections | **0 / 0** | 1 / 5 | 3 / 12 |
| Median cost, inline / fan-out | $0.56 / $2.26 | $0.23 / $0.36 | $0.20 / $0.33 |

Every blocker, every run with a verdict, no noise, and a sixth to an eighth
of `/code-review`'s false-claim weight. `/code-review` found more of the
design keys.

**Track B — agent-authored PRs that maintainers rejected.** Six such PRs and
two merged controls; four with a toolchain that runs locally, four
reviewed by reading only. 120 cold runs plus a 24-run rerun, the
rejected candidates included; scorer agreement 94.5% (κ = 0.887). 24 runs
each, and here `/code-review` came out slightly ahead:

| | Punchcard | `/code-review` |
|---|---:|---:|
| Blocker keys | 13 / 21 | **14 / 21** |
| Design keys | 9.0 / 30 | **11.5 / 30** |
| False-claim weight per run | **0.17 / 0.21** | 0.38 / 0.50 |
| Wrong clean bills | 3 / 3 | 0 / 0 |
| Median cost | $0.93 | **$0.33** |

The lead comes mostly from two design keys, `V11440-D1` (3/3 against 0/3) and `P20249-D1`
(2.5/3 against 1.0/3), where `/code-review` ignored a PR description that
Punchcard took at its word. A prompt edit aimed at that was measured and
rejected (below). `/code-review` paid for its lead with 2.2–2.4× the
false-claim weight and, on the two merged controls, 4–9 noise sections
depending on scorer, against 0–1 across all 30 Punchcard control runs. It
gave no verdict in 24 runs, so it could not give a wrong clean bill;
Punchcard gave three.

Neither tool found the deepest objections. On five maintainer keys —
`P20249-B1`, `P13530-D1`, `P13530-D2`, `C8260-D1`, `S14634-D3` — every arm
scored 0 of 3. Both did find defects the maintainers merged: a concurrent
race in empty-token-file recovery in vitest#11323, caught in 18 of 18 runs
across all arms, and an AJV coercion that leaves fastify#7096's router
uncompiled, 15 of 18. The CPython GC over-traversal in pydantic#13530 was
found by `/code-review` and by Punchcard variants that were not shipped,
not by the shipped one.

**The shipped commit, re-run.** 20 cold runs of the exact v2.0 commit on
ten PRs, scorer agreement 100% (κ = 1.000): 12/12 Track A blockers, 9/14
Track B blockers, design 15/28, false-claim weight 0.00 / 0.15, no leaked
or leftover worktrees, median $2.02.

**Another model.** The same `SKILL.md` on Gemini 4 Neon Medium, 6 cold
runs on three PRs: 12/18 blockers — 8/8 on flask#5918, 4/8 on caddy#8260,
0/2 on requests#7520, where both runs gave a wrong clean bill. Zero false
claims, zero noise, a verdict on all six. On Gemini 4 Neon High with
parallel subagents the runs did not finish inside the harness's 600 s
timeout; medium with sequential passes did.

**Verify.** Three real fix rounds from merl#265 replayed, one run each.
All three ended where they should: `🟠 Ship after #1.` with one round left;
at the 2/2 cap, `🔴 Wrong shape. Stop patching c in the preview.` and
`Next: stop — hand to a human.`; and `✅ Verified. Ship.` $1.36–$1.78 a run.

### `/punchcard:design`, in short

Every attempt to bolt design search into `/punchcard`'s regression pipeline
lost its v2.0 benchmark (below). Moving architecture review into a separate
read-only skill improved design recall on **Stage 2B** — six brand-new
Aug–Dec 2026 PRs (4 maintainer-rejected PRs carrying 7 design keys, plus 2
merged controls) curated independently with zero repository overlap with
Track A or B. Pairs are `(Gemini / Opus)`, matching the v2.0 tables above:

| Stage 2B (18 cold runs / arm) | `/punchcard:design` v1.2 *(true held-out, Gem XHigh + Opus Max)* | `/code-review` *(same session, Gem XHigh + Opus Max)* | `/punchcard:design` v1.3 *(same-6-PR re-run, not held-out; Gem XHigh + Opus High)* |
|---|---:|---:|---:|
| Architectural design keys (consensus) | **9.5 / 21 (45.2%)** | 7.5 / 21 (35.7%) | 11.0 / 21 (52.4%) |
| `pytest#14881` + `tailscale#22359` (3 keys) | **5.5 / 9** | 0.0 / 9 | 5.5 / 9 |
| False-claim weight per run (G / O) | **0.17** / 0.28 | 0.22 / **0.22** | 0.17 / 0.22 |
| Fake `🔴` / fake blockers (G / O) | **0 / 0** | 0 / 0 | 0 / 0 |
| Noise sections (G / O) | **3 / 3** | 19 / 23 | 0 / 3 |
| Explicit verdict | **18 / 18** | 0 / 18 | 18 / 18 |
| Median cost / wall time | $0.52 / **66.2 s** | **$0.33** / 76.7 s | $0.50 / 62.4 s |

Why v1.2 is the headline and v1.3 is shown separately: `v1.3` added compact
`<details>` Evidence cards and precision edits informed by v1.2's Stage 2B
failures, then re-ran on those same 6 PRs under Opus 5.5 High (on the
unchanged Gemini scorer alone, `v1.2 → v1.3` moved `9/21 → 10/21`, +1 hit,
with noise `3 → 0`). Across all **120 scored runs** (including in-sample
Track B dev `14.5/30` v1.0 / `13.5/30` v1.1 vs `11.5/30` `/code-review` and
`9.0/30` B0): **0 fake `🔴`** and **0 / 30 `🔴`** on scored control runs.

What did not pass and stays on the record:
- **Unseen Track A (v1.2, 18 runs):** recall was `9.0 / 27 (33.3%)` — equal
  to bare Opus 5.5 (`9.0/27`), below `/code-review` (`14.5/27`) and B0
  (`17.0/35`), with 6 of 9 keys unanimously zero (including `S-D2`) and
  false-claim weight `0.22 / 0.22` (3×–4× cleaner than `/code-review`, 2.2×
  higher than B0's `0.10`). `v1.3` has zero Track A or full Track B runs.
- **Strict pre-registered gates:** every stage missed at least one strict
  threshold (`+9.5 pp` vs `+15 pp` on true held-out Stage 2B; per-scorer
  false weight `> 0.21` on Opus; `🟠 Reshape` on merged control `uv#23528`
  in `2/3` v1.2 and `3/3` v1.3 runs — 0 false claims, 12/12 scorer judgments
  `defensible`, stricter than the maintainers' merge decision).
- **Real entry-point smoke & open limits:** `🟢` or `🟡` does not mean a
  design is cleared — on the four rejected Stage 2B PRs, `3/12` v1.2 runs
  (all `marimo`) and `4/12` v1.3 runs (including `tokio#8630` run-3) returned
  `🟢` or `🟡`. Two real `--plugin-dir` smoke runs verified `commands/design.md`,
  non-HEAD branch reads via `git show`, and `--output` File mode cleanly
  (`0` dirty, `0` worktrees, `0` subagents), with one miss (`n=1`,
  `vitest#11440` returned `🟢`). Live autonomous fixer loops have not yet
  been benchmarked
  ([full report + raw data](benchmarks/design-opus-5-5-2026-12.md)).

<details>
<summary><strong>Built, measured, rejected</strong> — the features that didn't survive their own numbers</summary>

A reviewer that only ever adds features is a wrapper. These were built,
measured against real work, and removed or never shipped — each with the
number that killed it on the record:

- **Auto mode** — a Stop hook that reviewed on every turn. No automatic
  trigger fits the workflow; one line in `AGENTS.md` does the job exactly
  ([ROADMAP](ROADMAP.md), item 5).
- **Cheaper finder models** — measured and rejected: they lost a blocker
  that had never been missed ([CHANGELOG](CHANGELOG.md), 1.1.0).
- **A mandatory contract-enumeration sweep** — lifted the tail keys and
  dropped the stable fives; reverted, with the diagnosis written down
  ([stability report](benchmarks/stability-2026-08.md)).
- **The finding count** — "aim for three to five" was being read as a
  search budget and crowded out a blocker; removed, and the review got
  cheaper, not longer ([stability report](benchmarks/stability-2026-08.md)).
- **Inline PR comments** — split design-level cards across Files Changed
  and broke the verdict's reading order in live tests; one coherent review
  per PR instead ([ROADMAP](ROADMAP.md), item 7).

Measured for v2.0 against the baseline that shipped
([v2.0 report](benchmarks/v2.0-opus-5-5-2026-12.md)):

- **A router for the constitution** (`INDEX.md`) — +17.7% fan-out cost
  ($32.33 against $27.47), lost zod's `Z-N1` (0/4 against 2/4), no gain in
  recall or precision.
- **Deterministic static leads** (a script that hands the finders leads) —
  the top bet before the sprint. Track A blockers 22.5/24 against 24/24,
  Track A inline false-claim weight 0.44 / 0.67 against 0.22 / 0.11, Track B
  blockers 12/21 against 13/21 and design 5.5/30 against 9.0/30, +8–19%
  cost.
- **A fourth, design-only finder**, run on some diffs — +41.9% Track A
  fan-out cost ($38.99 against $27.47), +28.7% on Track B ($46.19 against
  $35.90), Track B design 8.5/30 against 9.0/30, and the one failed run in
  Track B's 144: a finder killed by the harness's subagent timeout at
  827.8 s, leaving four worktrees behind.
- **A clean finder subagent** that does not load the project's
  `CLAUDE.md` — clean on Track A (24/24 blockers, 0.00 false-claim weight,
  6/8 coverage), then failed the Track B blocker gate: 11/21 against 13/21,
  `C8260-B4` down to 0/3; Track B design 7.5/30 against 9.0/30, +38.7% cost
  ($49.81 against $35.90).
- **A prompt edit against deferring to the PR description** — one targeted
  24-run Track B rerun, scorer agreement 100%. It lifted `C8260-B4` from
  1/3 to 3/3 (14/21 blockers), but the keys it was aimed at did not move:
  `V11440-D1` 0/3, the `P13530` keys 0/3, `P20249-B1` 0/3. Design fell to
  7.0/30 against 9.0/30.

</details>

The cost, measured on Opus 5.5: Punchcard is the more expensive review. A
median $0.56 inline and $2.26 fanned out on Track A, $0.93 on Track B,
against $0.20–$0.36 for `/code-review` and the bare model. The extra buys
claims proven by running both trees wherever the toolchain runs, all 27
Track A blockers, and a
false-claim weight a sixth to an eighth of `/code-review`'s on Track A,
less than half on Track B.

## Keeping it in the loop

There is no hook and no daemon: you decide when a change deserves the
reviewer. The cheapest way to make that automatic for the agents
working in a repository is to say so in `AGENTS.md` or `CLAUDE.md`:

```markdown
Punchcard loop (live autonomous fixer loop not yet benchmarked end-to-end;
at most 6 Punchcard runs per task, counted here, never reset by a rebase or fallback):
1. Run `punchcard-design` on the branch with `--output design-review.md full` (`0/2`).
2. Before each regression check (`punchcard` `0/2`, then `punchcard verify` `1/2` and `2/2`):
   if commits landed since the last design read and a design re-read is left (`< 2/2`),
   run `punchcard-design --output design-review.md` again (reads only what changed).
   At most one design read ahead of each regression check.
3. After any design read: `Next: stop — hand to a human.` (`🔴`) → stop and hand to a human.
   `Next: reshape #N, then proceed (…)` (`🟠`) → one bounded reshape pass (at most one commit
   per `🟠` card, one concern per commit, touched functions + at most one helper, keeping every
   fix's invariant), then proceed straight to the regression check. Never commit a reshape
   after the last regression check (if no `/punchcard` or `/punchcard:verify` follows, treat
   `🟠` as report-only).
4. Run `punchcard` with `--output punchcard-review.md`. Fix blockers with `design-review.md`
   in hand so fixes land in the owning layer; probes in `punchcard-review-probes/` are the proofs.
5. If you fixed anything, run `punchcard verify --review punchcard-review.md` and follow its `Next:` line
   (two verify rounds at most: on `Next: stop — hand to a human.`, stop and say so).
```

Both files carry their round (`0/2` → `2/2`) in a hidden first line, so the
interleaved loop (`D 0/2 → P → D 1/2 → V1 → D 2/2 → V2`) survives new sessions
and different agents without back-edges. Because `verify`'s rebase/missing-SHA
fallback or `full` can reset skill-level counters (while design re-reads keep
advancing on rebase), the caller's monotonic 6-run cap is the hard ceiling.

## Punchcard and friends

A bug hunter and Punchcard look for different defects. Claude Code's
`/code-review`, the one the benchmarks measure against, hunts runtime bugs
and returns a flat list — sometimes with the blocker, sometimes without it,
never with a decision. Punchcard splits the job cleanly: `/punchcard:design`
checks whether the change has the right architectural shape before code
hardens, and `/punchcard` proves regressions by running both trees — always
with one verdict. Measured from both sides on the same PRs, each catches
things the other doesn't. The deepest catch of the August Sonnet campaign —
[a merged fix whose emitted schema accepts exactly what its own parser
rejects](assets/zod-catch.md) — was Punchcard's alone; on Stage 2B's
`pytest#14881` and `tailscale#22359` keys, `/punchcard:design` scored 5.5/9
where `/code-review` scored 0/9, while `/code-review` caught more on
`tokio#8630` (6/6 against 3/6 for v1.2). So run both, whatever your harness
calls its bug reviewer.

## Contributing

Issues and pull requests are welcome — a review that missed something, a
false positive, a harness where the install stumbles. A reproducible diff
(or PR link) is the perfect bug report.

## License

MIT
