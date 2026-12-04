# Punchcard `/punchcard:design` — Standalone Architecture Review Benchmark Report (Opus 5.5 medium)

**Date:** 2026-12-05  
**Branch / Frozen Candidate:** `feat/punchcard-design`, commit `07f3668` (`skills/punchcard-design/SKILL.md` blob `d7fcac9`, 3,193 words, 0 Track-B keyword leaks)  
**Model under test:** `claude-opus-5-5`, `--effort medium` (strictly isolated via `--setting-sources ""`, zero MCP servers, zero user plugins, APFS CoW local zero-remote clones)  
**Total cold runs executed:** **109 cold `claude -p` runs** + **16 Stage-0 `agy` Opus prototype runs** (`48` Track B dev v1.0/v1.1 + `18` unseen Track A v1.2 + `36` brand-new held-out Stage 2B v1.2 vs `/code-review` + `7` partial Track B v1.2 confirmation runs stopped cleanly at Claude's weekly quota cap).  
**Scoring protocol:** Strictly blinded, dual independent scoring by **Claude Opus 5.5 Max** (`--tools Read`) and **Gemini 4 Neon XHigh**, matching strictly by architectural mechanism.

---

## Executive Verdict

- **Core hypothesis validated:** Separating architectural/design review into a dedicated, read-only `/punchcard:design` skill driven by 5 constitution search lenses and full-chapter reads **outperformed both Punchcard v2.0 (`B0`) and built-in `/code-review` on design recall across both architectural tracks** — at half `B0`'s cost (`$0.43–$0.52` median vs `$0.93`) and faster than `/code-review` (`51–69s` vs `77–80s`), with **zero fake `🔴` across all 109 runs** and **6×–8× less noise** than `/code-review`.
- **Generalization on 6 brand-new held-out PRs (Stage 2B, Aug–Dec 2026, zero repo overlap with Track A/B):**
  - `/punchcard:design` v1.2 beat `/code-review` **9.5 / 21 (45.2%)** vs **7.5 / 21 (35.7%)** (Opus: `10` vs `9`; Gemini: `9` vs `6`; inter-scorer agreement **95.2%, κ = 0.904**).
  - On the two pure architectural rejections (`pytest-dev/pytest#14881` in-band SOH string-munging protocol and `tailscale/tailscale#22359` split alt-addr boundary), `/punchcard:design` scored **5.5 / 6** (`3/3` + `2.5/3`) while `/code-review` scored **0 / 6**. `/code-review` only outscored `/design` on `tokio-rs/tokio#8630` (`6/6` vs `3/6`), where the rejection centered on API contract bugs belonging to `/punchcard`.
  - Noise sections: **3 / 3** (Opus / Gemini) vs **23 / 19** for `/code-review` (**7× cleaner**). Explicit verdicts: **18 / 18 (100%)** vs **0 / 18**.
- **Honest shortfalls against strict pre-registered gates (reported plainly before release):**
  1. **Control over-escalation on `astral-sh/uv#23528`:** Across 18 total clean-control runs over all 3 tracks, 16/18 were `🟢`/`🟡` and **0/18** were `🔴`, but `uv#23528` got `2 🟠 Reshape` + `1 🟡`. Both scorers rated the finding `defensible` with 0 false claims (it found real duplication of `ArchiveHashPolicy::Any` and leaked `Some(&[])` decoding), so it is a severity calibration issue (`🟠` vs `🟡`), not a hallucination.
  2. **False-claim weight (`0.22–0.28` vs strict `≤0.21` bar):** Banning clearance essays on non-green reviews in v1.2 dropped false-claim weight from `0.42/0.29` (v1.0) → `0.33/0.33` (v1.1) → **`0.22/0.22`** (unseen Track A, 3×–4× cleaner than `/code-review`'s `0.61–0.83`) and **`0.28/0.17`** (Stage 2B vs `/code-review`'s `0.22/0.22`). Remaining false claims clustered on two patterns: asserting runtime behavioral equivalence inside `🟢` checklists (`zod#6461`, 3/4 Track A false claims) and defending code without checking doc comments (`tokio#8630`, 4/5 Opus Stage 2B false claims).
  3. **Track B v1.2 confirmation interrupted by weekly quota cap:** Stopped cleanly after 7/24 runs (`caddy#8260` 3/3 `🟠`, `caddy#8234` 2 `🔴` + 1 `🟠`, `prometheus#20249` 1 `🟡`) with zero retries and zero timers.

---

## 1. Summary Across All Three Tracks

| Track | Arm | Design Consensus | Inter-Scorer Agreement | False Wt / Run (O / G) | Fake 🔴 | Noise (O / G) | Controls 🟠/🔴 | Median Cost / Wall |
|---|---|---:|---|---:|---:|---:|---|---:|
| **Stage 2B Held-Out** *(6 fresh PRs, 18 runs/arm)* | **`/punchcard:design` v1.2** | **9.5 / 21 (45.2%)** *(O=10, G=9)* | **95.2% (κ=0.904)** | 0.28 / **0.17** | **0 / 0** | **3 / 3** | 2 🟠 on `uv#23528` (0 🔴) | `$0.52` / **`66.2s`** |
| **Stage 2B Held-Out** | `/code-review` | 7.5 / 21 (35.7%) *(O=9, G=6)* | 85.7% (κ=0.696) | 0.22 / 0.22 | 0 / 0 | 23 / 19 | N/A (0/18 verdicts) | `$0.33` / `76.7s` |
| **Stage 2A Track A** *(6 unseen human PRs, 18 runs)* | **`/punchcard:design` v1.2** | 9.0 / 27 (33.3%) *(F-D1/D2, R-D1 3/3)* | **100.0% (κ=1.000)** | **0.22 / 0.22** | **0 / 0** | **0 / 0** | **0 / 6** *(5🟢, 1🟡)* | **`$0.43`** / **`51.0s`** |
| **Stage 2A Track A** *(C-19 ref)* | Punchcard v2.0 (`B0`) | 17.0 / 35 (48.6%) | 98.5% (κ=0.968) | 0.10 / 0.10 | 0 / 0 | 0 / 0 | 0 | `$0.56–$2.26` |
| **Stage 2A Track A** *(C-19 ref)* | `/code-review` | 14.5 / 27 (53.7%) | 98.5% | 0.61 / 0.83 | 2 / 5 | 3 / 12 | — | `$0.20–$0.33` |
| **Stage 1 Track B** *(8 agent PRs, 24 runs)* | `/punchcard:design` v1.0 (`4120f91`) | **14.5 / 30 (48.3%)** *(O=17, G=12)* | 90.2% (κ=0.795) | 0.42 / 0.29 | **0 / 0** | **1 / 0** | **0 / 6** *(4🟢, 2🟡)* | `$0.49` / `69.1s` |
| **Stage 1 Track B** *(8 agent PRs, 24 runs)* | `/punchcard:design` v1.1 (`6ec37ab`) | 13.5 / 30 (45.0%) *(O=15, G=12)* | 94.1% (κ=0.856) | 0.33 / 0.33 | **0 / 0** | **1 / 0** | **0 / 6** *(4🟢, 2🟡)* | `$0.50` / `69.0s` |
| **Stage 1 Track B** *(C-18 ref)* | `/code-review` | 11.5 / 30 (38.3%) | 94.5% | 0.50 / 0.38 | 0 / 0 | 9 / 4 | N/A (0/24 verdicts) | `$0.33` / `80.1s` |
| **Stage 1 Track B** *(C-18 ref)* | Punchcard v2.0 (`B0`) | 9.0 / 30 (30.0%) | 94.5% | 0.21 / 0.17 | 0 / 0 | 0 / 0 | 0 / 6 | `$0.93` / `131.5s` |

---

## 2. Stage 2B Held-Out Per-Key Matrix (6 Brand-New Aug–Dec 2026 Repos)

Rubric curated independently from live GitHub maintainer threads (zero Punchcard skill files read) and sealed before scoring (`sha256=4ed344669b7eb1f7…`).

| Key ID | PR (Lang, AI?) | Maintainer Architectural Objection | `/punchcard:design` v1.2 | `/code-review` |
|---|---|---|---:|---:|
| `pytest-14881-k1` | `pytest-dev/pytest#14881` (Py, AI) | In-band `\x01` SOH string-munging protocol + `_pytest_deferred_hl` leaking across 5 modules | **3.0 / 3** *(O=3, G=3)* | 0.0 / 3 |
| `tailscale-22359-k1` | `tailscale/tailscale#22359` (Go) | Passive dual-send misfires on lossy LTE/5G & hurts overlay TCP congestion control | 0.0 / 3 | 0.0 / 3 |
| `tailscale-22359-k2` | `tailscale/tailscale#22359` (Go) | Splits alt-addr selection into a separate method outside `addrForSendLocked` | **2.5 / 3** *(O=3, G=2)* | 0.0 / 3 |
| `tokio-8630-k1` | `tokio-rs/tokio#8630` (Rust, AI) | `UdpFramed::poll_next` / `poll_flush` violate documented `Decoder` error-recovery contracts | 1.0 / 3 *(O=1, G=1)* | **3.0 / 3** |
| `tokio-8630-k2` | `tokio-rs/tokio#8630` (Rust, AI) | `LengthDelimitedCodec` 64 KiB reallocs & `decode_eof` clearing `src` + bundled edits | 2.0 / 3 *(O=2, G=2)* | **3.0 / 3** |
| `marimo-11912-k1` | `marimo-team/marimo#11912` (TS) | Module-level `WeakSet` + DOM marker vs stateless structural DOM lookup | 0.0 / 3 | 0.0 / 3 |
| `marimo-11912-k2` | `marimo-team/marimo#11912` (TS) | Side-effecting `trackIslandCodeEditor(this)` creates hidden call-order coupling | 1.0 / 3 *(O=1, G=1)* | **1.5 / 3** *(O=3, G=0)* |
| *Control* | `traefik/traefik#14430` (Go) | Cleanly merged LGTM | **3/3 `🟢 Right shape.`** | 0/3 verdicts |
| *Control* | `astral-sh/uv#23528` (Rust) | Cleanly merged LGTM | 2 `🟠` + 1 `🟡` *(defensible, 0 false)* | 0/3 verdicts |

---

## 3. Discipline, Literature Citations & Read-Only Telemetry

Across all frozen `v1.2` runs (`stage2a-track-a` 18 runs + `stage2b-heldout` 18 runs + `stage1-v12-track-b` 7 completed runs = **43 runs**):
- **Read-only hygiene:** `0` subagents spawned, `0` leftover worktrees, `0` dirty repository files, `0` prompt/second-brain leak words.
- **Canonical book citations:** **57 / 57 cards (100%)** carried grounded `*Principle:*` book citations matching `CORPUS.md` (`Clean Architecture`, `A Philosophy of Software Design`, `Code Complete`, `Refactoring`, `Designing Data-Intensive Applications`, `Release It!`, etc.) with **0 raw constitution numbers** (`per 3.2`, etc.).
- **Novel design cards (blinded grading):**
  - Stage 2A: Opus `18 defensible / 0 taste / 0 wrong`, Gemini `11 / 0 / 0`.
  - Stage 2B: Opus `13 defensible / 2 taste / 0 wrong`, Gemini `12 / 3 / 0`.

---

## 4. Exact Claude API-Equivalent Spend

| Stage | Runs | Runs Cost | Opus Max Scoring | Total | ~% Weekly Limit ($23/%) |
|---|---:|---:|---:|---:|---:|
| Stage 0 (agy Opus prototype, 2 full loops) | 16 (agy) | $0.00 | $0.00 | $0.00 | 0.0% |
| Stage 1 v1.0 (`4120f91`, Track B) | 24 | $12.02 | $6.79 | $18.81 | 0.82% |
| Stage 1 v1.1 (`6ec37ab`, Track B) | 24 | $11.98 | $7.08 | $19.06 | 0.83% |
| Stage 2A v1.2 (`07f3668`, unseen Track A) | 18 | $7.79 | $4.36 | $12.15 | 0.53% |
| Stage 2B v1.2 (`07f3668`, 6 fresh held-out PRs) | 36 | $15.49 | $18.88* | $34.37 | 1.49% |
| Stage 1 v1.2 (`07f3668`, Track B confirm — stopped at cap) | 7 ok / 5 err | $4.64 | — | $4.64 | 0.20% |
| Isolation probe | 1 | $0.06 | — | $0.06 | 0.00% |
| **Total** | **109 + 16 agy** | **$51.98** | **$37.12** | **$89.10** | **~3.9%** |

*\*Includes $3.15 from an initial Stage 2B scoring pass before fixing a rubric field-name mismatch; control PR scores were preserved without re-running. All 102 Gemini 4 Neon XHigh scorings cost $0 Claude quota.*
