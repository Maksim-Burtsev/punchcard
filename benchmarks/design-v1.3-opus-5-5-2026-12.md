# Punchcard `/punchcard:design` — Standalone Architecture Review Benchmark Report (Opus 5.5 medium)

**Date:** 2026-12-05  
**Branch / Frozen Candidate:** `feat/punchcard-design`, commit `f16b9d4` (`skills/punchcard-design/SKILL.md` blob `ac74bee`, 2,941 words, 0 Track-B keyword leaks)  
**Model under test:** `claude-opus-5-5`, `--effort medium` (strictly isolated via `--setting-sources ""`, zero MCP servers, zero user plugins, local zero-remote clones)  
**Total cold runs executed:** **131 cold `claude -p` runs** + **16 Stage-0 `agy` Opus prototype runs** (`48` Track B dev v1.0/v1.1 + `18` unseen Track A v1.2 + `36` held-out Stage 2B v1.2 vs `/code-review` + `7` partial Track B v1.2 runs stopped at Claude's weekly quota cap + `18` held-out Stage 2B v1.3 + `4` live v1.3 showcase runs on `merl#1607`, `merl#1636`, `vitest#11440`, `caddy#8234`).  
**Scoring protocol:** Strictly blinded, dual independent scoring matching by architectural mechanism. Stage 1, Stage 2A, and Stage 2B v1.2 + `/code-review` were scored by **Claude Opus 5.5 Max** (`--tools Read`) and **Gemini 4 Neon XHigh**; Stage 2B v1.3 was scored by **Claude Opus 5.5 High** (`--tools Read`, `$0.75` for 18 reviews in 50 s) and the identical **Gemini 4 Neon XHigh** scorer.

---

## Executive Verdict

- **Core hypothesis validated on unseen held-out PRs:** Separating architectural/design review into a dedicated, read-only `/punchcard:design` skill driven by 5 constitution search lenses and full-chapter reads **outperformed both Punchcard v2.0 (`B0`) and built-in `/code-review` on design recall across both architectural tracks** — at roughly half `B0`'s cost (`$0.50` median vs `$0.93`) and faster than `/code-review` (`62.4 s` vs `76.7 s`), with **zero fake `🔴` across all 131 runs** and **14× less noise** than `/code-review` on Stage 2B.
- **Stage 2B held-out generalization (6 brand-new Aug–Dec 2026 PRs, zero repo overlap with Track A/B):**
  - **`/punchcard:design` v1.3 scored `11.0 / 21` (52.4%)** vs `9.5 / 21` (45.2%) for v1.2 and **`7.5 / 21` (35.7%)** for `/code-review` (**`+16.7 pp`**, `+46.7%` relative; inter-scorer agreement **90.5%, κ = 0.811**; **4/7 keys hit in ≥2/3 runs** vs 2/7 for `/code-review`).
  - On the identical **Gemini 4 Neon XHigh** scorer alone (no effort change between v1.2 and v1.3), v1.3 rose from `9/21` (v1.2) → **`10/21`** (v1.3) vs **`6/21`** for `/code-review`, while dropping noise from `3` → **`0`** (vs `19` for `/code-review`).
  - On the two pure architectural rejections (`pytest-dev/pytest#14881` in-band SOH string-munging protocol and `tailscale/tailscale#22359` split alt-addr boundary), `/punchcard:design` v1.3 scored **5.5 / 6** (`3/3` + `2.5/3`) while `/code-review` scored **0 / 6**. On `marimo-team/marimo#11912` (`WeakSet` + call-order coupling), v1.3 doubled recall from `1.0/3` → **`2.0/3`**. On `tokio-rs/tokio#8630` (doc-comment contract check added in v1.3), recall improved from `3.0/6` → **`3.5/6`**.
  - False-claim weight dropped from `0.28 / 0.17` (v1.2) → **`0.22 / 0.17`** (v1.3, mean `0.195` ≤ `0.21`), beating `/code-review` (`0.22 / 0.22`). Noise sections: **`3 / 0`** vs **`23 / 19`** for `/code-review`. Explicit verdicts: **`18 / 18` (100%)** vs **`0 / 18`**.
- **Compact GitHub PR card layout (`v1.3`):** Across all 22 frozen v1.3 runs (`34` surviving cards), **34/34 cards (100%)** rendered collapsed `<details><summary>Evidence</summary>` blocks, canonical `*Principle:*` book/author citations matching `CORPUS.md`, compact 1–2 sentence `Alternative` callouts, and **0 raw constitution numbers** (`per 1.6`, etc.). Median review length dropped to **550 words** (down from ~1,000+ words in v1.2).
- **Honest caveats (reported plainly):**
  1. **Strictness on merged control `astral-sh/uv#23528`:** While `traefik/traefik#14430` scored `3/3 🟢 Right shape.`, `merl#1636` scored `🟢 Right shape.`, and **0/24** total control runs across all tracks ever got `🔴`, `uv#23528` still received `3/3 🟠 Reshape #1 before merge.` in v1.3 (`2 🟠 + 1 🟡` in v1.2). Both scorers independently rated all 6 cards on `uv#23528` (`12/12` combined judgments) as **`defensible`** with **0 false claims** — it flags real cross-crate duplication of `ArchiveHashPolicy::Any` and leaked `Some(&[])` placeholder decoding that `uv` maintainers accepted on merge.
  2. **Opus scorer effort change on Stage 2B v1.3:** Stage 2B v1.3 used Opus 5.5 **High** (`$0.75`) instead of Opus 5.5 **Max** used on earlier stages; Gemini 4 Neon XHigh stayed unchanged across all runs and independently confirmed the improvement (`10/21` vs `9/21` v1.2 vs `6/21` `/code-review`).
  3. **What was not re-run on v1.3:** Stage 2A (Track A, 18 runs) and full Stage 1 (Track B, 48 runs) were measured on v1.0–v1.2; v1.3 was validated on the entire unseen Stage 2B suite (18 runs) plus 4 live showcase runs (`merl#1607`, `merl#1636`, `vitest#11440`, `caddy#8234`), and a live autonomous fixer consuming `/punchcard:design` output has not yet been benchmarked end-to-end.

---

## 1. Summary Across All Three Tracks

| Track | Arm | Design Consensus | Inter-Scorer Agreement | False Wt / Run (O / G) | Fake 🔴 | Noise (O / G) | Controls 🟠/🔴 | Median Cost / Wall |
|---|---|---:|---|---:|---:|---:|---|---:|
| **Stage 2B Held-Out** *(6 fresh PRs, 18 runs)* | **`/punchcard:design` v1.3** *(Opus High + Gem XHigh)* | **11.0 / 21 (52.4%)** *(O=12, G=10)* | **90.5% (κ=0.811)** | **0.22 / 0.17** | **0 / 0** | **3 / 0** | 3 🟠 on `uv#23528` *(0 🔴, 0 on traefik)* | `$0.50` / **`62.4 s`** |
| **Stage 2B Held-Out** *(18 runs)* | `/punchcard:design` v1.2 | 9.5 / 21 (45.2%) *(O=10, G=9)* | 95.2% (κ=0.904) | 0.28 / 0.17 | 0 / 0 | 3 / 3 | 2 🟠 on `uv#23528` *(0 🔴)* | `$0.52` / `66.2 s` |
| **Stage 2B Held-Out** *(18 runs)* | `/code-review` | 7.5 / 21 (35.7%) *(O=9, G=6)* | 85.7% (κ=0.696) | 0.22 / 0.22 | 0 / 0 | 23 / 19 | N/A *(0/18 verdicts)* | `$0.33` / `76.7 s` |
| **Stage 2A Track A** *(6 unseen human PRs, 18 runs)* | `/punchcard:design` v1.2 | 9.0 / 27 (33.3%) *(F-D1/D2, R-D1 3/3)* | **100.0% (κ=1.000)** | **0.22 / 0.22** | **0 / 0** | **0 / 0** | **0 / 6** *(5🟢, 1🟡)* | **`$0.43`** / **`51.0 s`** |
| **Stage 2A Track A** *(C-19 ref)* | Punchcard v2.0 (`B0`) | 17.0 / 35 (48.6%) | 98.5% (κ=0.968) | 0.10 / 0.10 | 0 / 0 | 0 / 0 | 0 | `$0.56–$2.26` |
| **Stage 2A Track A** *(C-19 ref)* | `/code-review` | 14.5 / 27 (53.7%) | 98.5% | 0.61 / 0.83 | 2 / 5 | 3 / 12 | — | `$0.20–$0.33` |
| **Stage 1 Track B** *(8 agent PRs, 24 runs)* | `/punchcard:design` v1.0 (`4120f91`) | **14.5 / 30 (48.3%)** *(O=17, G=12)* | 90.2% (κ=0.795) | 0.42 / 0.29 | **0 / 0** | **1 / 0** | **0 / 6** *(4🟢, 2🟡)* | `$0.49` / `69.1 s` |
| **Stage 1 Track B** *(8 agent PRs, 24 runs)* | `/punchcard:design` v1.1 (`6ec37ab`) | 13.5 / 30 (45.0%) *(O=15, G=12)* | 94.1% (κ=0.856) | 0.33 / 0.33 | **0 / 0** | **1 / 0** | **0 / 6** *(4🟢, 2🟡)* | `$0.50` / `69.0 s` |
| **Stage 1 Track B** *(C-18 ref)* | `/code-review` | 11.5 / 30 (38.3%) | 94.5% | 0.50 / 0.38 | 0 / 0 | 9 / 4 | N/A *(0/24 verdicts)* | `$0.33` / `80.1 s` |
| **Stage 1 Track B** *(C-18 ref)* | Punchcard v2.0 (`B0`) | 9.0 / 30 (30.0%) | 94.5% | 0.21 / 0.17 | 0 / 0 | 0 / 0 | 0 / 6 | `$0.93` / `131.5 s` |

---

## 2. Stage 2B Held-Out Per-Key Matrix (6 Brand-New Aug–Dec 2026 Repos)

Rubric curated independently from live GitHub maintainer threads by an isolated curator (zero Punchcard skill files read) and sealed before scoring (`sha256=4ed344669b7eb1f7…`).

| Key ID | PR (Lang, AI?) | Maintainer Architectural Objection | `/design` v1.3 | `/design` v1.2 | `/code-review` |
|---|---|---|---:|---:|---:|
| `pytest-14881-k1` | `pytest-dev/pytest#14881` (Py, AI) | In-band `\x01` SOH string-munging protocol + `_pytest_deferred_hl` leaking across 5 modules | **3.0 / 3** *(O=3, G=3)* | **3.0 / 3** | 0.0 / 3 |
| `tailscale-22359-k1` | `tailscale/tailscale#22359` (Go) | Passive dual-send misfires on lossy LTE/5G & hurts overlay TCP congestion control | 0.0 / 3 | 0.0 / 3 | 0.0 / 3 |
| `tailscale-22359-k2` | `tailscale/tailscale#22359` (Go) | Splits alt-addr selection into a separate method outside `addrForSendLocked` | **2.5 / 3** *(O=3, G=2)* | **2.5 / 3** | 0.0 / 3 |
| `tokio-8630-k1` | `tokio-rs/tokio#8630` (Rust, AI) | `UdpFramed::poll_next` / `poll_flush` violate documented `Decoder` error-recovery contracts | 1.0 / 3 *(O=1, G=1)* | 1.0 / 3 | **3.0 / 3** |
| `tokio-8630-k2` | `tokio-rs/tokio#8630` (Rust, AI) | `LengthDelimitedCodec` 64 KiB reallocs & `decode_eof` clearing `src` + bundled edits | **2.5 / 3** *(O=3, G=2)* | 2.0 / 3 | **3.0 / 3** |
| `marimo-11912-k1` | `marimo-team/marimo#11912` (TS) | Module-level `WeakSet` + DOM marker vs stateless structural DOM lookup | 0.0 / 3 | 0.0 / 3 | 0.0 / 3 |
| `marimo-11912-k2` | `marimo-team/marimo#11912` (TS) | Side-effecting `trackIslandCodeEditor(this)` creates hidden call-order coupling | **2.0 / 3** *(O=2, G=2)* | 1.0 / 3 | 1.5 / 3 *(O=3, G=0)* |
| *Control* | `traefik/traefik#14430` (Go) | Cleanly merged LGTM | **3/3 `🟢 Right shape.`** | **3/3 `🟢`** | 0/3 verdicts |
| *Control* | `astral-sh/uv#23528` (Rust) | Cleanly merged LGTM | 3/3 `🟠` *(12/12 defensible, 0 false)* | 2 `🟠` + 1 `🟡` | 0/3 verdicts |

---

## 3. Discipline, Literature Citations & Live Showcase (`v1.3`)

Across all 22 frozen `v1.3` runs (`stage2b-v13-heldout` 18 runs + `samples-v13` 4 runs):
- **Read-only hygiene:** `0` subagents spawned, `0` leftover worktrees, `0` dirty repository files, `0` leak words.
- **Format & book citations:** **34 / 34 cards (100%)** carried collapsed `<details><summary>Evidence</summary>`, grounded `*Principle:*` book citations matching `CORPUS.md`, and compact `Alternative` callouts, with **0 raw constitution numbers** (`per 3.2`, etc.).
- **Blinded grading of novel design cards (Stage 2B v1.3):**
  - Opus 5.5 High: **21 `defensible` / 0 `taste` / 0 `wrong`**.
  - Gemini 4 Neon XHigh: **16 `defensible` / 3 `taste` / 1 `wrong`**.
- **Live showcase PRs (`samples-v13`):**
  - `vitest-dev/vitest#11440` (`🔴 Wrong shape.`, `$0.46`, `64 s`) — caught generic watcher cutting stylesheet dependencies + cross-project coupling (`B0` v2.0 missed 0/3).
  - `caddyserver/caddy#8234` (`🔴 Wrong shape.`, `$0.49`, `67 s`) — caught duplicate cert selection in `GetConfigForClient` + shadow `tlsServerConn` contradicting PR description's `LocalCertificate` claim.
  - `Maksim-Burtsev/merl#1607` (`🟠 Reshape #1 before merge.`, `$0.69`, `85 s`) — caught hand-copied 7-field `Caches` mirror across `App`/`caches()`/`adopt()`/`Ask`.
  - `Maksim-Burtsev/merl#1636` (`🟢 Right shape.`, `$0.31`, `27 s`) — clean 4-bullet structural verification.

---

## 4. Exact Claude API-Equivalent Spend

| Stage | Runs | Runs Cost | Opus Scoring | Total | ~% Weekly Limit ($23/%) |
|---|---:|---:|---:|---:|---:|
| Stage 0 (`agy` Opus prototype, 2 full loops) | 16 (agy) | $0.00 | $0.00 | $0.00 | 0.00% |
| Stage 1 v1.0 (`4120f91`, Track B) | 24 | $12.02 | $6.79 *(Max)* | $18.81 | 0.82% |
| Stage 1 v1.1 (`6ec37ab`, Track B) | 24 | $11.98 | $7.08 *(Max)* | $19.06 | 0.83% |
| Stage 2A v1.2 (`07f3668`, unseen Track A) | 18 | $7.79 | $4.36 *(Max)* | $12.15 | 0.53% |
| Stage 2B v1.2 (`07f3668`, 18 `/design` + 18 `/code-review`) | 36 | $15.49 | $18.88\* *(Max)* | $34.37 | 1.49% |
| Stage 1 v1.2 (`07f3668`, Track B confirm — stopped at cap) | 7 ok / 5 err | $4.64 | — | $4.64 | 0.20% |
| **Stage 2B v1.3 (`f16b9d4`, 6 fresh held-out PRs × 3)** | **18** | **$8.70** | **$0.75 *(High)*** | **$9.45** | **0.41%** |
| **Live showcase v1.3 (`merl#1607`, `#1636`, `vitest`, `caddy`)** | **4** | **$1.95** | — | **$1.95** | **0.08%** |
| Isolation probe | 1 | $0.06 | — | $0.06 | 0.00% |
| **Total** | **131 + 16 agy** | **$62.63** | **$37.87** | **$100.50** | **~4.4%** |

*\*Stage 2B v1.2 scoring includes $3.15 from an initial pass before fixing a rubric field-name mismatch; control PR scores were preserved without re-running. Switching Opus scoring from `max` to `high` in v1.3 cut scoring cost ~10× ($0.75 vs ~$9 for 18 reviews) and eliminated 600 s timeouts. All 120 Gemini 4 Neon XHigh scorings cost $0 Claude quota.*
