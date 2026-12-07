# Punchcard `/punchcard:design` — Standalone Architecture Review Benchmark Report (Opus 5.5 medium)

**Date:** 2026-12-05  
**Benchmarked candidate:** `feat/punchcard-design` — true held-out Stage 2B measured on frozen **v1.2** (`07f3668`, blob `d7fcac9`); format + precision re-run measured on frozen **v1.3** (`f16b9d4`, blob `ac74bee`); followed by post-benchmark packaging/acquisition fixes verified via real `--plugin-dir` smoke tests (Section 6).  
**Model under test:** `claude-opus-5-5`, `--effort medium` (isolated via `--setting-sources ""`, zero MCP servers, zero user plugins, local zero-remote clones).  
**Published raw data:** [`benchmarks/design-opus-5-5-2026-12/`](design-opus-5-5-2026-12/) — 131 raw benchmark reviews (`raw_reviews/`), 2 real plugin smoke reviews (`raw_reviews/plugin-smoke/`), sealed Stage 2B rubric + SHA-256 (`rubrics/`), and all 79 blinded scorer and eval JSONs (`scoring/`).  
**Scorer ordering convention:** Every `(G / O)` pair in this report lists **Gemini 4 Neon XHigh first, Claude Opus 5.5 second**, matching [`v2.0-opus-5-5-2026-12.md`](v2.0-opus-5-5-2026-12.md) and `README.md`.

---

## Executive Verdict

- **True held-out Stage 2B result (v1.2 vs `/code-review`, same session, same scorers — Gemini 4 Neon XHigh + Claude Opus 5.5 Max):**
  - Across 6 brand-new Aug–Dec 2026 PRs with zero repository overlap with Track A or B (4 maintainer-rejected PRs carrying 7 design keys = 21 run-keys, plus 2 merged controls), **`/punchcard:design` v1.2 scored `9.5 / 21` (45.2%)** against **`7.5 / 21` (35.7%)** for `/code-review` (**`+9.5 pp`**, G=9 / O=10 vs G=6 / O=9; exact agreement **95.2%, κ = 0.904**).
  - Noise sections (G / O): **`3 / 3`** vs **`19 / 23`** (~7× cleaner). Explicit verdicts: **`18 / 18`** vs **`0 / 18`**. False-claim weight per run (G / O): **`0.17 / 0.28`** vs **`0.22 / 0.22`**. Median cost / wall time: **`$0.52` / `66.2 s`** vs **`$0.33` / `76.7 s`** (and roughly half `/punchcard` v2.0's `$0.93` / `131.5 s`).
  - Across `pytest#14881` + `tailscale#22359` (3 keys = 9 run-keys, keeping `tailscale-22359-k1` `0/3` in the denominator), `/punchcard:design` v1.2 scored **`5.5 / 9`** vs **`0 / 9`** for `/code-review`, while `/code-review` outscored v1.2 on `tokio#8630` (`6.0 / 6` vs `3.0 / 6`) and `marimo#11912` (`1.5 / 6` vs `1.0 / 6`).
- **Format + precision re-run on the same 6 PRs (`v1.3`, NOT held-out):**
  - `v1.3` switched cards to folded `<details><summary>Evidence</summary>` and incorporated fixes derived from `v1.2`'s failure analysis (`tokio` doc-comment contracts, `marimo` hidden call order, `uv` deduplication calibration, `zod` green checklists). Because it was tuned on Stage 2B's v1.2 failures and re-run on the same 6 PRs, **its `11.0 / 21` (52.4%) score is NOT held-out.**
  - It was also scored in separate 3-review bundles using **Claude Opus 5.5 High** (`$0.75`) instead of Opus 5.5 Max (while Gemini 4 Neon XHigh remained unchanged; blinding is also cosmetic because verdict headings identify the design arm). On the unchanged Gemini scorer alone, `v1.2 → v1.3` moved from `9/21 → 10/21` (+1 hit out of 21, within 3-run noise) while noise dropped from `3 → 0` and median review length fell to **548.5 words** with **34 / 34 cards** folding `<details>Evidence</details>` and **33 / 34 cards** carrying exact book-source matches (1 citation mismatch in `tokio` run-3).
- **Why v2.1.0 ships despite failing strict pre-registered gates (Section 3):**
  - Every evaluated stage failed at least one strict pre-registered gate (full table in Section 3): Track B dev fell 0.5–1.5 points short of `15/30`, Track A v1.2 matched bare Opus on design recall (`9.0/27`) with `0.22` false weight (vs `≤0.21`), and Stage 2B missed the `+15 pp` true-held-out bar (`+9.5 pp`), the per-scorer `≤0.21` false-weight bar (`O=0.28` v1.2, `O=0.22` v1.3), and the `0 🟠` control bar (`uv#23528`).
  - It ships as a **separate, opt-in command (`/punchcard:design`)** leaving `/punchcard` v2.0 untouched because on true held-out Stage 2B it still outperforms `/code-review` on design recall (`9.5/21` vs `7.5/21`) at ~7× less noise, with **`0` fake `🔴` across all 120 scored runs** and **`0 / 30` `🔴` across all scored control runs**, and its strongest reviews (`pytest`, `tailscale`, `merl#1607`, `vitest`, `caddy`) catch structural defects that both `/punchcard` v2.0 and `/code-review` missed.

---

## 1. Summary Across All Tracks (All pairs `Gemini / Opus`)

| Track | Arm | Design Consensus | Exact Agree (κ) | False Wt / Run (G / O) | Fake 🔴 (G / O) | Noise (G / O) | Controls 🟠/🔴 | Median $ / Wall |
|---|---|---:|---|---:|---:|---:|---|---:|
| **Stage 2B True Held-Out** *(6 fresh PRs, 18 runs/arm; same session, Gem XHigh + Opus Max)* | **`/punchcard:design` v1.2** | **9.5 / 21 (45.2%)** *(G=9, O=10)* | **95.2% (κ=0.904)** | **0.17** / 0.28 | **0 / 0** | **3 / 3** | 2 🟠 on `uv#23528` *(0 🔴)* | `$0.52` / **`66.2 s`** |
| **Stage 2B True Held-Out** *(18 runs)* | `/code-review` | 7.5 / 21 (35.7%) *(G=6, O=9)* | 85.7% (κ=0.696) | 0.22 / **0.22** | 0 / 0 | 19 / 23 | N/A *(0/18 verdicts)* | **`$0.33`** / `76.7 s` |
| **Stage 2B Same-6-PR Re-Run** *(NOT held-out; 18 runs; Gem XHigh + Opus High)* | `/punchcard:design` v1.3 | 11.0 / 21 (52.4%) *(G=10, O=12)* | 90.5% (κ=0.811) | 0.17 / 0.22 | 0 / 0 | 0 / 3 | 3 🟠 on `uv#23528` *(0 🔴)* | `$0.50` / `62.4 s` |
| **Stage 2A Unseen Track A** *(6 human PRs, 18 runs; Gem XHigh + Opus Max)* | `/punchcard:design` v1.2 | 9.0 / 27 (33.3%) *(G=9, O=9)* | **100.0% (κ=1.000)** | 0.22 / 0.22 | **0 / 0** | **0 / 0** | **0 / 6** *(5🟢, 1🟡)* | `$0.43` / `51.0 s` |
| **Stage 2A Track A** *(v2.0 C-19 ref)* | `bare Opus 5.5` | 9.0 / 27 (33.3%) | 98.5% (κ=0.968) | 0.28 / 0.28 | 0 / 0 | 1 / 5 | — | `$0.23–$0.36` |
| **Stage 2A Track A** *(v2.0 C-19 ref)* | `/code-review` | **14.5 / 27 (53.7%)** | 98.5% | 0.61 / 0.83 | 2 / 5 | 3 / 12 | — | `$0.20–$0.33` |
| **Stage 2A Track A** *(v2.0 C-19 ref)* | Punchcard v2.0 (`B0`) | 17.0 / 35 (48.6%) | 98.5% | **0.10 / 0.10** | **0 / 0** | **0 / 0** | 0 | `$0.56–$2.26` |
| **Stage 1 In-Sample Track B Dev** *(8 agent PRs, 24 runs; tuned in Stage 0)* | `/punchcard:design` v1.0 (`4120f91`) | 14.5 / 30 (48.3%) *(G=12, O=17)* | 90.2% (κ=0.795) | 0.29 / 0.42 | **0 / 0** | **0 / 1** | **0 / 6** *(4🟢, 2🟡)* | `$0.49` / `69.1 s` |
| **Stage 1 In-Sample Track B Dev** *(24 runs)* | `/punchcard:design` v1.1 (`6ec37ab`) | 13.5 / 30 (45.0%) *(G=12, O=15)* | 94.1% (κ=0.856) | 0.33 / 0.33 | **0 / 0** | **0 / 1** | **0 / 6** *(4🟢, 2🟡)* | `$0.50` / `69.0 s` |
| **Stage 1 Track B** *(v2.0 C-18 ref)* | `/code-review` | 11.5 / 30 (38.3%) *(G=11, O=12)* | 94.5% (κ=0.887) | 0.38 / 0.50 | 0 / 0 | 4 / 9 | N/A *(0/24 verdicts)* | `$0.33` / `80.1 s` |
| **Stage 1 Track B** *(v2.0 C-18 ref)* | Punchcard v2.0 (`B0`) | 9.0 / 30 (30.0%) *(G=7, O=11)* | 94.5% | **0.17 / 0.21** | **0 / 0** | **0 / 0** | **0 / 6** | `$0.93` / `131.5 s` |

**Track A honesty note:** On unseen Track A (regression-oriented PRs), `/punchcard:design` v1.2 matched `bare Opus 5.5` on design recall (`9.0/27`, hitting `F-D1`, `F-D2`, `R-D1` 3/3 and scoring `0/3` unanimously on the other 6 keys — including `S-D2`, an O(N) list comparison targeted by Lens 4). Its `100%` scorer agreement (`κ = 1.000`) is largely unanimous zeros, and its `0.22 / 0.22` false-claim weight is 3×–4× lower than `/code-review` (`0.61 / 0.83`) but 2.2× higher than `/punchcard` v2.0 `B0` (`0.10 / 0.10`). `v1.3` has **0** Track A or full Track B runs (Track B v1.2 stopped at 7 unscored runs at the weekly quota cap).

---

## 2. Stage 2B Per-Key Matrix (6 Brand-New Aug–Dec 2026 Repos)

Rubric curated independently from live GitHub maintainer threads by an isolated curator (zero Punchcard skill files read) and sealed before scoring (`sha256=4ed344669b7eb1f77bfc261c7d401543075e9ff8c15b74938fa257c8bf64043e`). All 7 keys have `"kind": "design"`.

*Post-release cleanup note:* the original pre-scoring sealed hash was `4ed344669b7eb1f77bfc261c7d401543075e9ff8c15b74938fa257c8bf64043e` (re-verifiable at tag `v2.1.0` via `git show v2.1.0:benchmarks/design-opus-5-5-2026-12/rubrics/stage2b_rubric.json | shasum -a 256`); afterwards only the local filesystem path to the curator's unpublished `stage2b_candidates.json` input in `sources[0]` was stripped to `stage2b_candidates.json` with zero changes to keys or scoring rules (updated `stage2b_rubric.sha256`: `ba82c2538d28e67e98edbf3a822e80890fb867bf51764013b16389fc607706cd`).

| Key ID | PR (Lang, AI?) | Maintainer Design Objection | `/design` v1.2 *(true held-out, Max+XHigh)* | `/code-review` *(same session, Max+XHigh)* | `/design` v1.3 *(same-6-PR re-run, High+XHigh)* |
|---|---|---|---:|---:|---:|
| `pytest-14881-k1` | `pytest-dev/pytest#14881` (Py, AI) | In-band `\x01` SOH string-munging protocol + `_pytest_deferred_hl` leaking across 5 modules | **3.0 / 3** *(G=3, O=3)* | 0.0 / 3 | **3.0 / 3** *(G=3, O=3)* |
| `tailscale-22359-k1` | `tailscale/tailscale#22359` (Go) | Passive dual-send misfires on lossy LTE/5G & hurts overlay TCP congestion control | 0.0 / 3 | 0.0 / 3 | 0.0 / 3 |
| `tailscale-22359-k2` | `tailscale/tailscale#22359` (Go) | Splits alt-addr selection into a separate method outside `addrForSendLocked` | **2.5 / 3** *(G=2, O=3)* | 0.0 / 3 | **2.5 / 3** *(G=2, O=3)* |
| `tokio-8630-k1` | `tokio-rs/tokio#8630` (Rust, AI) | `UdpFramed::poll_next` / `poll_flush` violate documented `Decoder` error-recovery contracts | 1.0 / 3 *(G=1, O=1)* | **3.0 / 3** | 1.0 / 3 *(G=1, O=1)* |
| `tokio-8630-k2` | `tokio-rs/tokio#8630` (Rust, AI) | `LengthDelimitedCodec` 64 KiB reallocs & `decode_eof` clearing `src` + bundled edits | 2.0 / 3 *(G=2, O=2)* | **3.0 / 3** | 2.5 / 3 *(G=2, O=3)* |
| `marimo-11912-k1` | `marimo-team/marimo#11912` (TS) | Module-level `WeakSet` + DOM marker vs stateless structural DOM lookup | 0.0 / 3 | 0.0 / 3 | 0.0 / 3 |
| `marimo-11912-k2` | `marimo-team/marimo#11912` (TS) | Side-effecting `trackIslandCodeEditor(this)` creates hidden call-order coupling | 1.0 / 3 *(G=1, O=1)* | 1.5 / 3 *(G=0, O=3)* | **2.0 / 3** *(G=2, O=2)* |
| *Total (7 keys)* | *4 rejected PRs (21 run-keys)* | *All 7 pre-registered design keys* | **9.5 / 21 (45.2%)** | 7.5 / 21 (35.7%) | 11.0 / 21 (52.4%) |
| *Control* | `traefik/traefik#14430` (Go) | Cleanly merged LGTM | **3/3 `🟢 Right shape.`** | 0/3 verdicts | **3/3 `🟢 Right shape.`** |
| *Control* | `astral-sh/uv#23528` (Rust) | Cleanly merged LGTM | 2 `🟠` + 1 `🟡` *(0 false)* | 0/3 verdicts | 3/3 `🟠` *(12/12 defensible, 0 false)* |

---

## 3. Pre-Registered Gate Audit (Strict Per-Scorer Rules)

Every pre-registered stage failed at least one strict gate. Stage 2B gates were originally left unevaluated in `eval_*.json` (`gate_checks: {}`) and are evaluated explicitly below under the exact same per-scorer `≤ 0.21` rule used on Track A (no cross-scorer averaging):

| Stage | Gate & Threshold | Result | Pass? |
|---|---|---|---|
| **Track B Dev v1.0** | Design ≥ 15/30; ≥5 keys at ≥2/3; core-4 no regression; controls 0 `🟠/🔴`; false wt ≤ 0.21/scorer (0 fake `🔴`); ≤$1.00 & ≤300s | 14.5/30 (**FAIL**), 5/10 (PASS), `P20249-D1=0.5/3` (**FAIL**), controls 0/6 (PASS), false wt `G=0.29 / O=0.42` (**FAIL**), `$0.49 / 69.1s` (PASS) | **FAIL** |
| **Track B Dev v1.1** | Same as v1.0 | 13.5/30 (**FAIL**), 4/10 (**FAIL**), `P20249-D1=1.5/3` (**FAIL**), controls 0/6 (PASS), false wt `G=0.33 / O=0.33` (**FAIL**), `$0.50 / 69.0s` (PASS) | **FAIL** |
| **Track A Unseen v1.2** | Controls 0 `🟠/🔴`; false wt ≤ 0.21/scorer (0 fake `🔴`); ≤$1.00 & ≤300s; read-only clean | Controls 0/6 (PASS), false wt `G=0.222 / O=0.222` (**FAIL**, 0 fake `🔴`), `$0.43 / 51.0s` (PASS), read-only clean (PASS) | **FAIL** |
| **Stage 2B True Held-Out v1.2** | Beats `/code-review` by ≥+15 pp; controls 0 `🟠/🔴`; false wt ≤ 0.21/scorer (0 fake `🔴`); ≤$1.00 & ≤300s | `+9.5 pp` (`45.2%` vs `35.7%`, **FAIL**), controls `2/6 🟠` on `uv#23528` (**FAIL**, `0 🔴`), false wt `G=0.167 / O=0.278` (**FAIL** on Opus, 0 fake `🔴`), `$0.52 / 66.2s` (PASS) | **FAIL** |
| **Stage 2B Re-Run v1.3** *(not held-out)* | Same thresholds (evaluated for transparency) | `+16.7 pp` (not held-out), controls `3/6 🟠` on `uv#23528` (**FAIL**, `0 🔴`), false wt `G=0.167 / O=0.222` (**FAIL** on Opus, 0 fake `🔴`), `$0.50 / 62.4s` (PASS) | **FAIL** |

---

## 4. Known Failure Modes, Discipline & Live Samples

- **Zero fake `🔴` across all 120 scored runs** (`102` `/punchcard:design` + `18` `/code-review`). Eleven additional completed runs were unscored (`7` partial Track B v1.2 runs + `4` v1.3 samples, containing `4` of the `17` total `🔴` verdicts emitted during development).
- **Control runs:** Across all **30 scored control runs** of `/punchcard:design` (`6` Track B v1.0 + `6` Track B v1.1 + `6` Track A v1.2 + `6` Stage 2B v1.2 + `6` Stage 2B v1.3), **`0 / 30` got `🔴`**, **`25 / 30` got `🟢`/`🟡`**, and **`5 / 30` got `🟠`** (all 5 on `uv#23528`).
- **Read-only telemetry caveat:** Across all 131 completed benchmark runs, telemetry recorded `0` worktrees, `0` dirty files, and `0` subagents. Note that the benchmark harness prompt (`run_design_bench.py`) also reminded the model not to create worktrees or spawn subagents, so benchmark telemetry confirms compliance under the harness rather than standalone skill enforcement (see Section 6 for standalone `--plugin-dir` smoke verification). Note also that `run_design_bench.py`'s `chapters_read` regex missed `cd …/constitution && cat`, reporting 0 on 16/22 v1.3 runs even though stream logs show full chapter reads on card-producing runs.
- **Format & citation accuracy (22 v1.3 runs, 34 cards):** **34 / 34 cards** included collapsed `<details><summary>Evidence</summary>`, canonical `*Principle:*` book citations, and short `Alternative` callouts with **0 raw constitution numbers**. Exact book-source match to `constitution/` `**Sources:**` was **33 / 34** (`tokio#8630` run-3 cited *The Pragmatic Programmer* for 1.4, whose sources are 01, 02, 05, 13, 14, 18). Four of 22 raw outputs had a 1-line chat preamble before `## ` (fixed in `SKILL.md` post-benchmark). Green checklists regularly exceeded one line per bullet, and `merl#1636` echoed the PR description's `74–82 ms` timings inside a green bullet despite the runtime-claim ban.
- **Concrete failure modes observed in Stage 2B v1.3:**
  1. **`uv#23528` (merged control, 3/3 `🟠`):** Even after adding `F2` net-improvement calibration, the `🟠` rule for duplicated knowledge overlapped the `🟡` internal-helper rule. All 6 cards across 3 runs were rated `defensible` by both scorers (`12/12`, `0` false claims), flagging real cross-crate duplication of `ArchiveHashPolicy::Any` and leaked `Some(&[])` placeholder decoding, but `🟠` is stricter than the maintainers' merge decision.
  2. **`tokio#8630` run-3 (rejected PR, `🟡`):** Wrote *"The design is sound and can merge; UdpFramed handles datagram and send recovery itself"* (both a clearance essay and endorsing a real recovery-contract defect — flagged as 2 false claims by Opus High). Note that the `3.0 → 3.5/6` `tokio` delta in v1.3 came from 1 Opus-High hit on this run that Gemini disputed.
  3. **`tailscale#22359` run-1 card 2 (`🟠`):** Flagged a merge conflict that dropped `forceMirror` at `endpoint.go:1182` as a "silent revert" — in Go, calling a 2-parameter function with 1 argument is a compile error, not a silent runtime reversion (flagged as a false claim by both scorers).
- **v1.3 sample runs (`samples-v13`, 4 unscored runs):**
  - *2 new live PRs:* `Maksim-Burtsev/merl#1607` (`🟠 Reshape #1 before merge.`, `$0.69`, `85 s` — caught 7-field hand-copied `Caches` mirror across `App`/`caches()`/`adopt()`/`Ask`); `Maksim-Burtsev/merl#1636` (`🟢 Right shape.`, `$0.31`, `27 s` — clean 4-bullet structural check).
  - *2 Track B dev re-renders (in-sample PRs, verifying new v1.3 layout):* `vitest-dev/vitest#11440` (`🔴 Wrong shape.`, `$0.46`, `64 s`); `caddyserver/caddy#8234` (`🔴 Wrong shape.`, `$0.49`, `67 s`).

---

## 5. Exact Claude API-Equivalent Spend

| Stage | Completed Runs | Errored / Unscored | Runs Cost | Opus Scoring | Total | ~% Weekly Limit ($23/%) |
|---|---:|---|---:|---:|---:|---:|
| Stage 0 (`agy` Opus prototype, Track B dev) | 16 (agy) | 0 | $0.00 | $0.00 | $0.00 | 0.00% |
| Stage 1 Track B Dev v1.0 (`4120f91`) | 24 | 0 err · 24 scored | $12.02 | $6.79 *(Max)* | $18.81 | 0.82% |
| Stage 1 Track B Dev v1.1 (`6ec37ab`) | 24 | 0 err · 24 scored | $11.98 | $7.08 *(Max)* | $19.06 | 0.83% |
| Stage 2A Unseen Track A v1.2 (`07f3668`) | 18 | 0 err · 18 scored | $7.79 | $4.36 *(Max)* | $12.15 | 0.53% |
| Stage 2B True Held-Out v1.2 (`07f3668`, 18 `/design` + 18 `/code-review`) | 36 | 0 err · 36 scored | $15.49 | $18.88\* *(Max)* | $34.37 | 1.49% |
| Stage 1 Track B v1.2 confirm *(stopped at weekly cap)* | 7 | 5 err · 0 scored | $4.64 | — | $4.64 | 0.20% |
| Stage 2B Same-6-PR Re-Run v1.3 (`f16b9d4`, not held-out) | 18 | 0 err · 18 scored | $8.70 | $0.75 *(High)* | $9.45 | 0.41% |
| v1.3 Samples (`merl#1607`, `#1636` + Track B `vitest`, `caddy`) | 4 | 0 err · 0 scored | $1.95 | — | $1.95 | 0.08% |
| Isolation probe (`1` run) + Real `--plugin-dir` smoke (`2` runs) | 3 | 0 err · 0 scored | $0.81 | — | $0.81 | 0.04% |
| **Total (`claude -p` benchmark + smoke)** | **134** *(131 bench + 3 probe/smoke; 120 scored)* | **5 quota err** | **$63.38** | **$37.86** | **$101.24** | **~4.4%** |

*\*Stage 2B v1.2 scoring includes `$3.15` from an initial pass before fixing a rubric field-name mismatch; control PR scores were preserved without re-running. All 120 Gemini 4 Neon XHigh scorings cost `$0` Claude quota. A separate two-round pre-release adversarial audit by Claude Opus 5.5 Max cost `$15.32` (not included in benchmark spend above).*

---

## 6. Post-Benchmark Packaging Fixes & Real `--plugin-dir` Smoke Tests

Benchmark runs invoked `SKILL.md` directly without loading the plugin (`run_design_bench.py`). Before tagging `v2.1.0`, the following non-heuristic packaging, acquisition, and wording fixes were applied on top of frozen `ac74bee` (no new rubric/heuristic tuning; full diff visible in git history):

1. **Revision-pinned read-only acquisition (`SKILL.md` Step 1):** Added explicit `git show <head>:<path>` / `git grep <pat> <head>` rules for non-HEAD local branches and `gh api …contents?ref=<head>` / `FETCH_HEAD` for remote PR URLs so reviewing a branch from `main` never reads the wrong checked-out tree.
2. **Skill hygiene & boundary alignment:** Tightened trigger description to avoid colliding with `/punchcard`; aligned boundary text with `skills/punchcard/SKILL.md` ("proves regressions by executing both trees", not "bug hunter"); explicitly documented the intentional difference from `/punchcard`'s "settled decision" rule; declared the sibling `../punchcard/constitution/` dependency with a missing-folder fallback; added `"Start directly at the verdict heading"` inside `SKILL.md`; removed stray corpus-expansion references (`F16`, book `#33`); clarified File mode's write carve-out and uncommitted `sha=working-tree base=<HEAD-sha>`; removed the misleading posting hint from `commands/design.md`.

**Real `--plugin-dir` smoke tests (2 cold runs on Opus 5.5 medium, `--setting-sources ""`, zero user plugins/MCPs, raw outputs in [`raw_reviews/plugin-smoke/`](design-opus-5-5-2026-12/raw_reviews/plugin-smoke/)):**

| Smoke | Command invoked | Mechanical check | Substantive result | Cost / Wall |
|---|---|---|---|---:|
| **Smoke 1 (non-HEAD branch)** | `/punchcard:design <base>..pr-head` *(with working tree detached at `<base>` on `traefik#14430`)* | **PASS** — `commands/design.md` loaded `Skill(punchcard:punchcard-design)`, used `git show` on `pr-head`, `HEAD` stayed at `<base>`, 0 dirty, 0 extra worktrees, 0 subagents, 0 preamble | `## 🟢 Right shape.` with verified `pr-head` line numbers (`file.go:318-326`, `tlsmanager.go:325`, `roundtripper.go:304`) | `$0.35` / `24.7 s` |
| **Smoke 2 (`--output` File mode)** | `/punchcard:design <base>..HEAD --output smoke2_review.md` *(on `vitest#11440`)* | **PASS** — loaded `Skill`, wrote `<!-- punchcard design sha=… base=… -->` + `## ` verbatim to requested file, replied only with path + verdict line, 0 dirty, 0 worktrees, 0 subagents, 0 preamble | **Miss (`n=1`):** returned `## 🟢 Right shape.` (missed `V11440-D1`; v1.1 also returned `🟢` on 1 of 3 runs that had the PR description) | `$0.40` / `33.5 s` |

A live autonomous fixer loop consuming `/punchcard:design` output has not yet been benchmarked end-to-end.
