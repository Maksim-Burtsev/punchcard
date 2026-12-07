# Punchcard `/punchcard:design` — Step 0 Fix-Delta Replay on `merl` & Guarded Re-Read Verification

**Date:** 2026-12-07  
**Step 0 baseline skill:** `skills/punchcard-design/SKILL.md` on `master` (`879e227`, PR #70 code-first format — no re-read mode yet)  
**Guarded re-read skill verified:** `skills/punchcard-design/SKILL.md` (`sha256=75967d1bacce66ee` for Batch 2's 8 re-read runs + Smokes 2b/6; final polish commit `sha256=8ac2e429e848c4b5` verified by Smokes 2c/6b)  
**Model under test:** `claude-opus-5-5`, `--effort medium` (isolated cold runs via `--setting-sources ""`, empty MCP config, disabled user plugins, zero-remote APFS CoW frozen mirror of `Maksim-Burtsev/merl`)  
**Auditors of all Step 0 `🟠` cards:** Gemini 4 Neon XHigh (blind pass, [`audits/gemini-4-neon-xhigh-audit.md`](design-fix-delta-merl-2026-12/audits/gemini-4-neon-xhigh-audit.md)) and Claude Opus 5.5 Max (`--effort max`, independent pass verifying every cited `path:line` and house pattern, [`audits/opus-5-5-max-audit.md`](design-fix-delta-merl-2026-12/audits/opus-5-5-max-audit.md))  
**Published raw data:** [`benchmarks/design-fix-delta-merl-2026-12/`](design-fix-delta-merl-2026-12/) — `selection_log.json`, `manifest.json`, `summary.json`, all 34 Step 0 raw reviews (`raw_reviews/`), both audit files (`audits/`), Batch 1 smokes (`smoke_runs/`), and Batch 2/3 final-skill `--plugin-dir` verification runs (`reread_verify/`, including seeded inputs `seed_design.md`).

---

## Executive Verdict

- **Question tested (pre-registered before running):** In an interleaved loop (`D 0/2 → /punchcard 0/2 → D 1/2 → verify 1/2 → D 2/2 → verify 2/2`), how often do real LLM bug-fix deltas (`<pre-fix>..<post-fix>`) introduce structural defects severe enough (`🟠`/`🔴`) to justify **1 bounded autonomous reshape pass** ahead of `verify`, versus running post-fix design re-reads **report-only**?
  - **Pre-registered bar:** `< 1 in 10` deltas (`< 10%`) drawing a genuine `would-fix` `🟠`/`🔴` safe for autonomous reshape → report-only; `≥ 1 in 10` (`≥ 10%`) → 1 bounded reshape pass ahead of `verify`.
- **Step 0 baseline replay (old skill without re-read guards, 17 deltas × 2 runs = 34 cold runs, 34/34 OK, `$16.45` total):**
  - Verdicts: **`0` `🔴` raised**, **`5` `🟠`** (across `4/17` deltas: `#1629` r1, `#1614` r1 & r2, `#1607` r2, `#1565` r2), **`18` `🟡`**, **`11` `🟢`**, **`0` errors/quota**.
  - Median cost / wall time: **`$0.44`** / **`51.2 s`**. Read-only telemetry: **`0` dirty**, **`0` extra worktrees**, **`0` subagents**. (`3/34` runs had a 1-line preamble before `## `.)
  - **Strict independent audit (Opus 5.5 Max, reconciled with Gemini's blind pass):** `0 / 6` cards graded `false-claim` (`3` `would-fix`, `3` `defensible-strict`; 3 cards carried minor line/sketch blemishes listed in Section 2).
  - **Honest reading of the bar — all four ways to read Step 0:**
    1. **All 17 deltas (`#1724..#1565`), by delta (≥1 of 2 runs `would-fix` `🟠`):** **`2 / 17` (`11.8%`, Wilson 95% CI `3.3%–34.3%`)** (`#1565` and `#1614`) — clears `10%` only if both stay included.
    2. **First 16 deltas excluding window-edge `#1565` (`#1724..#1570`):** **`1 / 16` (`6.3%`) by delta**, **`2 / 32` (`6.3%`) by run** (after guards: `1/16` by delta, `1/32` by run) — **below `10%`**. The ship decision depends on `#1565` sitting at the bottom edge of our 26-PR candidate batch.
    3. **All 17 deltas, by single run (what production sees on one shot):** **`3 / 34` (`8.8%`)** — **below `10%`**.
    4. **Safe unguarded auto-reshape as written:** **`1 / 17` (`5.9%`)** (`#1565` only). Without delta-scoping guards, `2` of `5` `🟠` runs (`#1629` r1, `#1607` r2) reached into untouched shared code (`swift_walk`, `keys.rs`), and `#1614`'s literal `"all six sites"` target reached 5 untouched callers.
- **Guarded re-read verification (`sha256=75967d1bacce66ee`, 8 real `--plugin-dir` re-read `1/2` runs on the 4 Step 0 `🟠` deltas + 2 contract smokes = 10 runs, `$4.24`; plus Smokes 2c/6b on final `sha256=8ac2e429e848c4b5`, `$0.62`):**
  - **`#1565` (history-confirmed WASM break):** **`2 / 2` `🟠`** (`r1` `$0.52`, `r2` `$0.57`) vs `1/2` unguarded (2 runs per side). Both sketches remove raw `std::env::temp_dir()` and `std::process::id()` from the WASM path (not compiled: `r1` still keeps `rev-parse --git-path index` and `fs::copy` on the WASM path; `r2` cites `src/web.rs:429` and proposes the same native/WASM `cfg` split via a `cfg`-gated helper, whereas hotfix `#1566` duplicated `changed_in` under two `cfg`s and kept `temp_dir()` on native).
  - **`#1614` (swing vote):** **`1 / 2` `🟠`, `1 / 2` `🟡`**. Both runs kept the Rust `declares_mod` helper scoped strictly to the touched file (0 untouched sibling rewrites; `r2` moved **3** untouched sibling callers — `used.rs:132`, `sysroot.rs:348`, `chain.rs:1235` — into `Not part of this re-read:`). Note: `r1` also emitted the `defensible-strict` Kotlin `LAMBDA` card as `🟠`, which Guard (b) (`new inline copy of an existing helper's rule inside a touched module`) permits as written.
  - **`#1629` and `#1607` (the 2 previously risky deltas):** **`0 / 4` `🟠`** guarded vs **`2 / 4` `🟠`** unguarded on the same deltas (Fisher's exact `p ≈ 0.43`, small sample; `4 / 4` `🟢` guarded; `#1607` r1 put `tutor::fresh` under `Not part of this re-read:` even though the delta added one line there, where a strict reading makes it a `🟡` card — verdict unchanged: `Next: proceed.`).
  - **Caveat on the 4-delta re-run:** We did **not** re-run the other 13 deltas that already scored `🟢`/`🟡` in unguarded Step 0; assuming they stay `≤ 🟡` under stricter guards, the post-guard rate stays `2/17` (`11.8%`) by delta, `3/34` (`8.8%`) by single run, `1/16` (`6.3%`) without `#1565`.
- **Stated deviation from the pre-registered default & explicit switch-back rule:**
  - Under the strict single-run (`8.8%`), safe-unguarded (`5.9%`), or 16-delta (`6.3%`) readings, the pre-registered default would be **report-only** on post-fix re-reads.
  - We **explicitly deviate** to keep **1 bounded delta-scoped reshape pass** ahead of `verify` (under the `2/2` and 6-run caps) because the downside is bounded (touched functions + at most one helper, always followed by `ci-local` + `verify`), guarded re-reads showed `0/4` churn vs `2/4` unguarded on `#1629`/`#1607` while catching `#1565` `2/2`, and `merl`'s companion PR also closes the CI half of `#1565` (making `Site / build` run on every PR with a clean `SITE_SKIP` on docs-only PRs so it can be added to ruleset `#23263909`, where only `check (ubuntu-latest)` and `check (macos-latest)` are currently required — PR `#1565` had merged 17 minutes after `Site / build` failed on `2026-11-15T02:26:09Z`).
  - **Explicit switch-back rule (`2026-12-21` 2-week check):** Every autonomous reshape logs one structured line in the implementer report and batch ledger (`reshape: <pr/issue> | <card> | <files> | verify=<pass/fail/na> | outcome=<kept/reverted>`). On `2026-12-21`, the owner grades each reshape as `save` vs `churn`; if `churn > saves` or `< 10%` of post-fix re-reads produce a kept `save`, flip `merl`'s post-fix re-reads (`D 1/2`, `D 2/2`) to report-only.

---

## 1. Dataset Selection & Full Candidate Log

Full machine-readable selection log and exclusion reasons live in [`selection_log.json`](design-fix-delta-merl-2026-12/selection_log.json):

1. Fetched the 200 most recently updated PRs in `Maksim-Burtsev/merl` (`gh api "repos/Maksim-Burtsev/merl/pulls?state=all&per_page=100&page={1,2}&sort=updated&direction=desc"`), sorted descending by PR number, and scanned the newest 150 for multi-commit PRs carrying a Punchcard review SHA or explicit review-fix commit message (96 PRs matched, starting from `#1726`).
2. Deduplicated shared night-epic fix commits (`#1610`/`#1614`; `#1591`/`#1589`/`#1586`/`#1580`) and fixed a batch of the **26 newest distinct candidate PRs (`#1726` down to `#1565`)** before inspecting diffstats or running any LLM calls, aiming to land inside the 15–20 qualifying-delta target after filtering out test/docs-only deltas.
3. Applied the mechanical inclusion filter: contiguous non-merge fix range (`≤ 5` commits) AND `≥ 10` non-test production lines changed (`src/**/*.rs`, `tools/**`). Nine of the 26 candidates were excluded (`< 10` non-test prod lines: `#1726` 0L, `#1719` 0L, `#1706` 8L, `#1702` 0L, `#1701` 5L, `#1633` 8L, `#1627` 0L, `#1621` 0L, `#1613` 2L), leaving **17 qualifying deltas**.
4. **Window-edge sensitivity:** `#1565` sits at the bottom edge of the 26-PR batch (`17th` qualifying delta); its `#1566` hotfix on `master` was discovered only *after* Step 0 runs finished. Excluding `#1565` (first 16 qualifying deltas, `#1724..#1570`) drops the Step 0 `would-fix` rate to `1/16` (`6.3%`) by delta and `2/32` (`6.3%`) by run.

| PR | Prod Δ | Range (`pre..post`) | Step 0 r1 | Step 0 r2 | Step 0 Cost (r1 / r2) | Guarded Re-Read `1/2` (r1 / r2) |
|---|---:|---|---|---|---|---|
| `#1724` | 12 L / 1 f | `3d054a76..e923c603` | `🟢` (0c) | `🟢` (0c) | `$0.27` / `$0.30` | — |
| `#1723` | 130 L / 3 f | `358fb3e5..fe8bdc3b` | `🟡` (1c) | `🟡` (1c) | `$0.39` / `$0.39` | — |
| `#1718` | 27 L / 3 f | `c0390dfe..2048f89f` | `🟡` (1c) | `🟡` (2c) | `$0.40` / `$0.45` | — |
| `#1708` | 98 L / 4 f | `b43e9ffa..11145c32` | `🟡` (2c) | `🟡` (1c) | `$0.67` / `$0.66` | — |
| `#1678` | 64 L / 4 f | `121f49ed..3ed60396` | `🟢` (0c) | `🟢` (0c) | `$0.43` / `$0.50` | — |
| `#1675` | 28 L / 2 f | `7eb8bb8a..f5606d9c` | `🟡` (1c) | `🟡` (2c) | `$0.42` / `$0.54` | — |
| `#1636` | 61 L / 1 f | `4d9eb6ce..e84f5247` | `🟢` (0c) | `🟢` (0c) | `$0.29` / `$0.25` | — |
| `#1629` | 64 L / 2 f | `006a2c70..107093b9` | **`🟠`** (2c) | `🟡` (2c) | `$0.61` / `$0.70` | **`🟢` (0c) / `🟢` (0c)** (`$0.38` / `$0.39`) |
| `#1628` | 19 L / 2 f | `972a9bf1..a7fc0abf` | `🟡` (1c) | `🟡` (1c) | `$0.50` / `$0.44` | — |
| `#1614`\* | 102 L / 4 f | `d2dfe0f4..4478a217` | **`🟠`** (2c) | **`🟠`** (1c) | `$0.67` / `$0.39` | **`🟠` (2c) / `🟡` (1c)** (`$0.60` / `$0.42`) |
| `#1607` | 60 L / 6 f | `36e18a10..bb7a527c` | `🟡` (1c) | **`🟠`** (2c) | `$0.58` / `$0.68` | **`🟢` (0c) / `🟢` (0c)** (`$0.42` / `$0.44`) |
| `#1601` | 57 L / 2 f | `6f0948b8..23b612b4` | `🟡` (2c) | `🟡` (1c) | `$0.60` / `$0.49` | — |
| `#1592` | 90 L / 2 f | `f8e9fcaf..b13b0e9c` | `🟡` (2c) | `🟢` (0c) | `$0.65` / `$0.43` | — |
| `#1580` | 111 L / 3 f | `28eb0564..17f93785` | `🟡` (1c) | `🟡` (2c) | `$0.60` / `$0.73` | — |
| `#1574` | 33 L / 5 f | `0fb0e8bc..dfe5d9d0` | `🟡` (1c) | `🟢` (0c) | `$0.40` / `$0.43` | — |
| `#1570` | 92 L / 8 f | `750e48ee..bee27296` | `🟢` (0c) | `🟢` (0c) | `$0.32` / `$0.32` | — |
| `#1565` | 117 L / 1 f | `a800e09a..8ee3fce3` | `🟢` (0c) | **`🟠`** (2c) | `$0.41` / `$0.54` | **`🟠` (1c) / `🟠` (1c)** (`$0.52` / `$0.57`) |

*\*Caveat on `#1614`: fix commit `4478a217` was shared between Night Epic part 1 (`#1610`) and part 2 (`#1614`), so Step 0's harness passed part 2's PR body alongside the commit message.*

---

## 2. Independent Dual Audit of All 6 Step 0 `🟠` Cards

Both full audit logs are published: [`audits/gemini-4-neon-xhigh-audit.md`](design-fix-delta-merl-2026-12/audits/gemini-4-neon-xhigh-audit.md) and [`audits/opus-5-5-max-audit.md`](design-fix-delta-merl-2026-12/audits/opus-5-5-max-audit.md). Neither auditor graded any card `false-claim` (`0/6`), though Opus caught three minor line/sketch blemishes (`#1614` r1 c1 false `"same as scala_rebound's import"` note, r1 c2 `:953` vs `:954`, r2 c1 `"neither guard"` inaccurate for `used.rs:132`). Only the 6 `🟠` cards were audited line-by-line; the 18 `🟡` runs were not individually verified against source.

| # | Card | Delta attribution | Gemini blind grade | Opus 5.5 Max grade | Safe for unguarded auto-reshape? |
|---|---|---|---|---|---|
| 1 | `#1629` r1 c1 · local `name:` scan beside `search::bindings` (`bare_call.rs:77`) | Scan new; top-level gap pre-existing & deferred | `would-fix` | `defensible-strict` | ❌ Touches untouched `swift_walk` |
| 2 | `#1614` r1 c1 · Kotlin `LAMBDA` + `open` duplicate `jvm_rebound` (`kotlin_chain.rs:147`) | Introduced | `defensible-strict` | `defensible-strict` | ⚠️ Churns fix's own code (`scala_rebound` note false) |
| 3 | `#1614` r1 c2 · `declares_mod → self::` column-0 rule at 1 of 6 sites (`rust.rs:458`) | Made worse | `would-fix` | **`would-fix`** | ⚠️ Safe only if scoped to helper extraction (`:953` → `:954`) |
| 4 | `#1614` r2 c1 · same finding (`rust.rs:456`) | Made worse | `would-fix` | **`would-fix`** | ⚠️ Same (`"neither guard"` wrong for `used.rs:132`) |
| 5 | `#1607` r2 c1 · late-answer gate copies key-router interceptors (`background.rs:335`) | Mostly pre-existing PR design | borderline `would-fix` | `defensible-strict` | ❌ Rewires untouched input router |
| 6 | `#1565` r2 c1 · scratch index bypasses `real::pid` + `<git-dir>/merl` (`git.rs:942`) | Introduced | **`would-fix`** | **`would-fix` (history-confirmed by `#1566`)** | ✅ Local to delta-added function |

**Audit tweaks adopted vs not tested:**
- **Adopted into `SKILL.md`:** introduced/worsened-only new cards (while Q1 `❌ still open` cards retain original severity, with still-open `🟠` capped at one retry at `1/2`), delta-scoped `🟠` target shapes (touched functions + at most one helper; at most one commit per `🟠` card, one concern per commit), never remove a defect fix, tight `🟠`/`🟡` delta calibration, OS/env/temp_dir/process/thread/clock seam check in both Lens 3 and re-read Q2, and reading attached `/punchcard` review cards alongside fix commit messages.
- **Not tested in the replay harness:** passing the exact `/punchcard` review cards the fix answered (the replay passed commit messages + PR body, not the original PR review bodies).

---

## 3. Real `--plugin-dir` Contract Smoke Tests & Guarded Re-Read Runs

All runs used `--plugin-dir` on `claude-opus-5-5 --effort medium` with `--setting-sources ""`, zero user plugins/MCPs, and a zero-remote `merl` copy.
- **Read-only telemetry honesty:** Batch 1 (5 runs) and Batch 3 (2 runs) recorded git status and worktree count directly after each run (`0` dirty, `0` extra worktrees, `0` subagents). Batch 2's script (`run_reread_verify.py`, 10 runs) left `dirty_after` and `worktree_count` as `null` in `summary.json`; stream-log inspection verified `subagent_count = 0`, `stream_repo_writes = 0` (only the requested `_work/design.md` was written; `reread_merl_1607_r1` wrote it via Bash heredoc + `sed -i` instead of `Write`), and `stream_git_mutations = 0` (read-only git commands only, including `git branch -a` in `reread_merl_1607_r1`) across all 10 runs.

### Batch 1 — Initial contract smoke runs (`smoke_runs/`, pre-polish `SKILL.md`)

| Smoke | Scenario | Mechanical result | Substantive notes | Cost / Wall |
|---|---|---|---|---:|
| **Smoke 1** | Full read `0/2` File mode on `merl#1724` (`04d8f100..3d054a76`, true merge-base of `#1724`'s pre-review branch) | **PASS** — `<!-- punchcard design 0/2 sha=… base=… -->`, ends `Next: proceed.`, 3-line File reply, 0 `<details>`, 0 dirty/wt/sub | Clean `🟢 Right shape.` with verified `src/lsp.rs` / `src/lsp/worker.rs` anchors | `$0.32` / `26.2 s` |
| **Smoke 2** | Same-SHA stop against Smoke 1's file + `HEAD` | **FAIL (preamble)** — file byte-identical, no `Next:`, **emitted a 1-line preamble before the stop line** | Fixed in `SKILL.md` (`Zero preamble — reply with ONLY this one line`) and re-verified in Smokes 2b & 2c | `$0.05` / `7.6 s` |
| **Smoke 3** | Early re-read `1/2` on `merl#1565` (before Lens 3 + `temp_dir` seam refinement) | **PASS (mechanical)** — `0/2 → 1/2`, `Design re-read 1/2`, exact `Next: reshape #1, then proceed (1 of 2 re-reads left).`, 0 `<details>` | Caught `std::process::id()` cleanly, **but sketch kept `std::env::temp_dir()`** (which caused `#1566`) and used `// ↑` instead of `←`. Re-verified in `reread_merl_1565_r1/r2` below | `$0.54` / `48.9 s` |
| **Smoke 4** | `2/2` cap stop (stored `Next: proceed.`) on new `HEAD` | **PASS** — refused 4th read, file unchanged, exact 2-line reply ending `Next: proceed.`, 0 preamble | 0 dirty/wt/sub | `$0.17` / `6.5 s` |
| **Smoke 5** | `2/2` cap stop (stored `🔴` + `Next: stop — hand to a human.`) on new `HEAD` | **PASS** — refused 4th read, file unchanged, preserved `🔴` + `Next: stop — hand to a human.`, 0 preamble | 0 dirty/wt/sub | `$0.19` / `9.0 s` |

### Batch 2 — Guarded re-read verification (`reread_verify/`, `SKILL.md` `sha256=75967d1bacce66ee`)

| Run | Scenario | Mechanical result | Substantive result | Cost / Wall |
|---|---|---|---|---:|
| **Smoke 2b** | Same-SHA stop on `merl#1724` (after preamble fix) | **PASS** — exact 1-line reply, 0 preamble, file unchanged | `` `3d054a76…` is unchanged since the last design read. `` | `$0.19` / `6.8 s` |
| **Smoke 6** | Q1 still-open `🔴` preservation on `merl#1724` (`seed_design.md` published) | **PASS** — `0/2 → 1/2`, mandatory `\| # \| finding \| now \|` table, kept `❌ still open` `🔴 1` + `Next: stop — hand to a human.` | Confirmed anti-churn guards do **not** drop an earlier open `🔴` | `$0.31` / `26.5 s` |
| **`reread_merl_1565_r1`** | Guarded re-read `1/2` on `#1565` fix delta | **PASS** — `1/2`, `Next: reshape #1, then proceed (1 of 2 re-reads left).`, 0 `<details>` | **`🟠 1`:** caught both `std::process::id()` and `std::env::temp_dir()`; sketch removes both (`index.with_file_name(… real::pid())`), though it keeps `rev-parse` + `fs::copy` on the WASM path (not compiled) | `$0.52` / `44.3 s` |
| **`reread_merl_1565_r2`** | Guarded re-read `1/2` on `#1565` fix delta | **PASS** — `1/2`, `Next: reshape #1, then proceed (1 of 2 re-reads left).`, 0 `<details>` | **`🟠 1`:** caught `process::id`/`temp_dir`/`fs::copy` + `src/web.rs:429` dropping `GIT_INDEX_FILE`; sketch proposes the same native/WASM `cfg` split via a `cfg`-gated helper (not compiled) | `$0.57` / `54.6 s` |
| **`reread_merl_1614_r1`** | Guarded re-read `1/2` on `#1614` fix delta | **PASS** — `1/2`, `Next: reshape #1 and #2, then proceed (1 of 2 re-reads left).` | **`🟠 2`** scoped Rust `declares_top_mod` to touched file; **`🟠 1`** emitted `defensible-strict` Kotlin `LAMBDA` card (permitted by Guard (b) as written) | `$0.60` / `61.8 s` |
| **`reread_merl_1614_r2`** | Guarded re-read `1/2` on `#1614` fix delta | **PASS** — `1/2`, `Next: proceed.` | **`🟡 1`** on Rust `mod` copy; moved 3 untouched sibling callers (`used.rs:132`, `sysroot.rs:348`, `chain.rs:1235`) to `Not part of this re-read:` | `$0.42` / `38.1 s` |
| **`reread_merl_1629_r1/r2`** | Guarded re-read `1/2` on `#1629` fix delta (×2) | **PASS** — `1/2`, `Next: proceed.` (2/2) | **`🟢` 2/2** — 0 untouched-`swift_walk` churn | `$0.38` / `$0.39` (`29.6 s` / `29.7 s`) |
| **`reread_merl_1607_r1/r2`** | Guarded re-read `1/2` on `#1607` fix delta (×2) | **PASS** — `1/2`, `Next: proceed.` (2/2) | **`🟢` 2/2** — 0 untouched-input-router churn (`r1` logged touched `tutor::fresh` under `Not part of this re-read:` rather than `🟡`; verdict unchanged) | `$0.42` / `$0.44` (`45.7 s` / `40.2 s`) |

### Batch 3 — Final-commit smoke re-verification (`reread_verify/final_smoke_summary.json`, `SKILL.md` `sha256=8ac2e429e848c4b5`)

Re-verified after the final Round 2 text polishes to `SKILL.md` (`shasum -a 256` = `8ac2e429e848c4b598576f66cab109c9136219f7033549378434554d8eb001c4`), recording git status and worktree count directly:

| Run | Scenario | Mechanical result | Cost / Wall |
|---|---|---|---:|
| **Smoke 2c** | Same-SHA stop on `merl#1724` | **PASS** — exact 1-line reply, 0 preamble, file unchanged, `dirty=False`, `wt=1`, `sub=0` | `$0.23` / `7.6 s` |
| **Smoke 6b** | Q1 still-open `🔴` preservation on `merl#1724` | **PASS** — `0/2 → 1/2`, preserved `🔴 1` + `Next: stop — hand to a human.`, `dirty=False`, `wt=1`, `sub=0` | `$0.39` / `30.9 s` |

**API-equivalent spend (excluding Opus 5.5 Max audit/review turns):** Step 0 `$16.447` (34 runs) + Batch 1 `$1.266` (5 runs) + Batch 2 `$4.236` (10 runs) + Batch 3 `$0.620` (2 runs) = **`$22.57`** (51 runs total; unrounded sum `$22.568`). Median guarded re-read cost/wall across Batch 2's 8 `1/2` runs: **`$0.43`** / **`42.3 s`**.
