# Punchcard Reference

Operational documentation for installing Punchcard across harnesses and CI runners, running autonomous file-mode review loops, and reading the full benchmark record. For the human overview see [`README.md`](../README.md); for agent discovery see [`llms.txt`](../llms.txt).

## Install by harness

### Any agent (recommended)

```bash
npx skills add Maksim-Burtsev/punchcard
```

Installs all three skills (`punchcard`, `punchcard-design`, `punchcard-brief`) into every supported harness found on the machine.

### Claude Code

As a plugin (registers `/punchcard`, `/punchcard:design`, `/punchcard:pr`, `/punchcard:verify`, and `/punchcard:brief`):

```
/plugin marketplace add Maksim-Burtsev/punchcard
/plugin install punchcard@punchcard   # plugin@marketplace
```

Or load it for one session without installing:

```bash
claude --plugin-dir path/to/punchcard
```

### Gemini CLI

```bash
npx skills add Maksim-Burtsev/punchcard -a gemini-cli
```

The repository root carries [`gemini-extension.json`](../gemini-extension.json), so it also installs as an extension:

```bash
gemini extensions install https://github.com/Maksim-Burtsev/punchcard
```

### Codex, Cursor, Copilot, OpenCode, Amp, Zed, Cline, Pi

```bash
npx skills add Maksim-Burtsev/punchcard -a codex     # or cursor, copilot, ...
```

Or copy the skill directories by hand (`punchcard-design` reads `../punchcard/constitution/` beside it):

```bash
cp -r skills/punchcard skills/punchcard-design skills/punchcard-brief .agents/skills/
```

Invoke as `$punchcard <target>` in Codex, `/punchcard <target>` elsewhere; add the word `post` next to the target to post the review into the PR/MR.

### Kiro, Windsurf, Goose, Droid, Hermes, Junie

```bash
npx skills add Maksim-Burtsev/punchcard -a <agent>
```

### Aider

```
/read-only skills/punchcard/SKILL.md
/read-only skills/punchcard-design/SKILL.md   # read-only architectural review (needs skills/punchcard/constitution/)
```

## CI workflows

A fresh runner has nothing installed, so load Punchcard explicitly from a checkout of this repository.

### GitHub Actions ([claude-code-action](https://github.com/anthropics/claude-code-action))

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

### GitLab CI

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

## Commands & modes

```
/punchcard                                   # review working tree, or current branch vs default
/punchcard main..feature                     # review a range
/punchcard <MR/PR url>                       # review a PR/MR, render in the conversation
/punchcard:design <url|branch>               # read-only architectural review grounded in the 30 books
/punchcard:design --output design-review.md  # file mode for autonomous pipelines
/punchcard:pr <url|number>                   # review a PR/MR and post the review into it
/punchcard --output review.md                # write the review to a file, repro probes next to it
/punchcard:verify <url|branch>               # after the fixes: were they fixed, did they break anything
/punchcard:verify --review review.md         # verify against a review written to a file
/punchcard:brief <url|branch>                # orient before reviewing: claim, map, invariants, the hunks
/punchcard:brief                             # brief for the current branch against the default branch
```

### File mode

`--output <path>` writes the review to that file instead of the reply (no posting, no prompt). Every small script or input that proved a surviving finding is copied to `<stem>-probes/` next to it (`review.md` → `review-probes/`), each naming its finding, the SHA it ran against, and the command that runs it, so the fixing agent runs the same proof. Worktrees and build outputs are still removed.

### Design review (`/punchcard:design`)

Strictly read-only (no worktrees, no builds, no test runs, no subagents). Audits the PR description's premises and trade-offs across five constitution lenses (owning layer, module depth and indirection rent, single authoritative home and house patterns, measured complexity and resource bounds, change shape), reads 1–3 matched chapters of `constitution/` in full, and filters every candidate through a five-point design gate.

In File mode (`--output <path>` / `--review <path>`), a hidden marker `<!-- punchcard design <k>/2 sha=<head> base=<base> -->` bounds committed-branch runs to one full read (`0/2`) plus at most two delta re-reads (`1/2`, `2/2`, stopping on an unchanged commit unless `full` or uncommitted `working-tree` is passed). Median cost on Opus 5.5 medium: ~$0.50 in ~62 s on full reads (~$0.43 in ~42 s across guarded re-reads).

### Regression pipeline (`/punchcard`)

Search and judgment run separately. First, `main` and the PR are checked out as temporary worktrees in a scratch directory, keeping your working tree read-only throughout and fencing any code that kills processes so it never reaches yours. In compiled projects, finders never build the project: the judge builds it once while finders read, and runs what they ask for.

| Pass | Reads the diff as | Returns |
|---|---|---|
| 1 | every changed value, traced to its last consumer — inside the repository and inside the packages it calls | where the value lands wrong |
| 2 | every guarantee a deleted line used to make | the place the new code makes it again, or doesn't |
| 3 | every changed behavior | the test that goes red when it is reverted, or the missing case |

One judge holds candidates against the constitution, executes `main` and the PR on the input that matters, drops unproven claims, and renders the verdict, summary table, and open code-first cards. Small, single-concern diffs skip the fan-out and run all three passes inline. On Opus 5.5 medium, median cost was $0.56 inline and $2.26 fanned out.

### Verify (`/punchcard:verify`)

Answers three questions after fixes land:
1. Was each finding fixed? (Re-runs the review's proof at the new `HEAD`, plus one blind sibling input per fixed blocker.)
2. Did a fix break something? (Two passes over the fix delta only.)
3. Is a fix fighting its mechanism? (A new blocker breaking an earlier finding's invariant triggers `🔴 Wrong shape. Stop patching <X>.` instead of another patch.)

Capped at two rounds via a hidden line stored with the review (`<!-- punchcard verify <k>/2 ... -->`). Always ends on one of three machine-readable lines:
- `Next: merge.`
- `Next: fix #N, then verify (1 of 2 left).`
- `Next: stop — hand to a human.`

### Posting (`/punchcard:pr`)

Posts one PR review on GitHub or one MR note on GitLab, with in-repo locations permalinked to the reviewed SHA. Code blocks stay unfolded in the posted body; only optional overflow (5+ extra call sites or a verbose probe log) folds into `<details>`. Re-running `/punchcard:pr` after a push verifies fixes against the posted review and updates it in place (archiving earlier cards in one folded block). Pass `full` after the target to force a full review instead.

### Pre-review brief (`/punchcard:brief`)

Produces four sections in fixed order: **The claim**, **The map** (before/after ASCII flow), **The invariants** (before/after table), and **The decision** (key diff hunks at real lines). No findings and no verdict. Two verbatim renders live in [`assets/demo-brief.md`](../assets/demo-brief.md); measurements are in [`benchmarks/brief-2026-09.md`](../benchmarks/brief-2026-09.md).

## Autonomous agent loop (`AGENTS.md` / `CLAUDE.md`)

There is no hook and no daemon. To run Punchcard automatically inside an agent's task loop, drop this block into `AGENTS.md` or `CLAUDE.md`:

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

## Full benchmark record

All raw reviews, rubrics, caveats, missed strict gates, Track B comparisons, cost numbers, and rejected experiments are published in [`benchmarks/`](../benchmarks/):

| Report | Scope | Key result |
|---|---|---|
| [`design-opus-5-5-2026-12.md`](../benchmarks/design-opus-5-5-2026-12.md) | 131 benchmark runs (120 scored) + 2 plugin smoke runs across Track B dev, unseen Track A, and 6 brand-new held-out 2026 PRs (Stage 2B) | Held-out Stage 2B (v1.2): **9.5/21 (45.2%)** vs **7.5/21 (35.7%)**, ~7× less noise, `$0.52` / `66 s`, 0 fake `🔴` in 120 scored runs; missed strict pre-registered gates (documented in report) |
| [`design-fix-delta-merl-2026-12.md`](../benchmarks/design-fix-delta-merl-2026-12.md) | 34 cold baseline runs across 17 `merl` review-fix deltas + 17 `--plugin-dir` smoke and guarded re-read runs | **2/17 (`11.8%`)** deltas (**1/16 = `6.3%`** excluding window-edge `#1565`), `0` `🔴`, `0/6` graded false-claim; guarded re-reads gave `0/4` vs `2/4` churn |
| [`v2.0-opus-5-5-2026-12.md`](../benchmarks/v2.0-opus-5-5-2026-12.md) | 300 cold runs on Opus 5.5 medium: Track A regressions + Track B maintainer-rejected agent PRs vs bare Opus 5.5 and `/code-review`, plus 5 rejected ablations and Gemini 4 Neon smoke | **27/27** Track A blockers vs 16/21 at 6–8× lower false-claim weight; on Track B `/code-review` slightly ahead on recall at 2.2–2.4× false-claim weight |
| [`three-way-sonnet-2026-08.md`](../benchmarks/three-way-sonnet-2026-08.md) | Five PRs on Sonnet 5 vs bare model and `/code-review` | Most blockers reported, deepest catch ([`assets/zod-catch.md`](../assets/zod-catch.md)) by Punchcard alone, zero disproven claims |
| [`with-without-2026-08.md`](../benchmarks/with-without-2026-08.md) | Four PRs by bare model, Punchcard, and `/code-review` on Opus | Zero below-altitude noise vs 2.3 nit sections per bare review, reviews 37% shorter |
| [`stability-2026-08.md`](../benchmarks/stability-2026-08.md) | Cold runs across PRs plus Go, JS, Rust, Java smokes | Blocker-class findings stable, zero noise |
| [`calibration-2026-08.md`](../benchmarks/calibration-2026-08.md) | Six PRs calibrating the initial reviewer | Four systematic faults found and fixed |

### Built, measured, rejected

Features built, measured against real PRs, and cut when the numbers didn't hold:
- **Auto mode (Stop hook)**, **inline PR comments** — see [`ROADMAP.md`](../ROADMAP.md).
- **Cheaper finder models** — lost a blocker that had never been missed ([`CHANGELOG.md`](../CHANGELOG.md), 1.1.0).
- **Mandatory contract-enumeration sweep** and **"aim for 3–5 findings" cap** — hurt stability or crowded out blockers ([`stability-2026-08.md`](../benchmarks/stability-2026-08.md)).
- **Constitution router (`INDEX.md`)**, **deterministic static leads**, **4th design-only finder**, **clean finder without `CLAUDE.md`**, and **PR-description skepticism prompt edit** — all five measured and rejected in [`v2.0-opus-5-5-2026-12.md`](../benchmarks/v2.0-opus-5-5-2026-12.md).
