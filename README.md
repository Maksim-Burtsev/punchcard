<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/mascot-dark.png">
    <img src="assets/mascot.png" alt="Punchcard" width="180">
  </picture>
</p>

<h1 align="center">punchcard</h1>

<p align="center">Architectural design review and execution-proven regression checks for any coding agent.</p>

<p align="center">
  <a href="https://github.com/Maksim-Burtsev/punchcard/releases"><img src="https://img.shields.io/github/v/release/Maksim-Burtsev/punchcard?style=flat&color=165e8a&label=release" alt="Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-4b5563?style=flat" alt="MIT License"></a>
  <a href="#install"><img src="https://img.shields.io/badge/install-npx%20skills%20add-165e8a?style=flat" alt="Install"></a>
</p>

<p align="center"><sub><a href="#what-it-catches">Examples</a> · <a href="#the-30-classics">30 Classics</a> · <a href="#how-it-fits-your-workflow">Commands</a> · <a href="#measured">Benchmarks</a> · <a href="#install">Install</a></sub></p>

Coding agents ship passing pull requests fast. Tests stay green and linters stay quiet while architectural debt piles up: private encodings leak into shared structs, core layers absorb one-off workarounds, and parallel state drifts out of sync.

Punchcard reviews the **shape** of a change first with `/punchcard:design`, and proves regressions by running `main` and your branch side by side with `/punchcard`.

## What it catches

Every example below is from a real open-source pull request. Each card puts the offending code next to the target shape (`🔴 NOW IN PR` → `🟢 TARGET SHAPE`) and cites the classic behind the rule.

### 1. Symptom workaround inside a shared core — [`vitest#11440`](https://github.com/vitest-dev/vitest/pull/11440) (TypeScript)

Tailwind triggered extra test reruns, so the PR made Vitest's general file watcher drop real Vite stylesheet links by file extension — breaking browser tests and letting one project silence another.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/specimens/specimen-vitest-dark.png">
    <img src="assets/specimens/specimen-vitest-light.png" alt="Punchcard design review on vitest-dev/vitest#11440: Wrong shape" width="880">
  </picture>
</p>

### 2. A safety cap that turns into an O(N) lock-held DoS — [`caddy#8260`](https://github.com/caddyserver/caddy/pull/8260) (Go)

The PR capped a UDP peer map at 65,536 entries to block flood attacks, yet once full every unknown datagram scanned all 65,536 entries while holding the mutex `WriteTo` needs on every HTTP/3 packet.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/specimens/specimen-caddy-8260-dark.png">
    <img src="assets/specimens/specimen-caddy-8260-light.png" alt="Punchcard design review on caddyserver/caddy#8260: O(N) lock-held scan" width="880">
  </picture>
</p>

### 3. Shadow state and code that contradicts the PR description — [`caddy#8234`](https://github.com/caddyserver/caddy/pull/8234) (Go)

The description claimed the server certificate came from `tls.ConnectionState`. The code actually ran certificate selection a second time on every TLS handshake and smuggled a copy through a custom `net.Conn` wrapper.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/specimens/specimen-caddy-8234-dark.png">
    <img src="assets/specimens/specimen-caddy-8234-light.png" alt="Punchcard design review on caddyserver/caddy#8234: shadow state and double lookup" width="880">
  </picture>
</p>

### 4. Private control bytes leaked into a public API — [`pytest#14881`](https://github.com/pytest-dev/pytest/pull/14881) (Python)

To defer syntax highlighting until display time, the PR hid `\x01` markers inside plain `ReprEntry.lines`, forcing six manual strip calls across four modules, leaking raw bytes onto the xdist wire, and making generic `_code` import assertion internals. Caught **3/3** by `/punchcard:design`, **0/3** by `/code-review`.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/specimens/specimen-pytest-dark.png">
    <img src="assets/specimens/specimen-pytest-light.png" alt="Punchcard design review on pytest-dev/pytest#14881: in-band markers and inverted layer" width="880">
  </picture>
</p>

### 5. Execution-proven regression (`/punchcard`) — [`requests#7520`](https://github.com/psf/requests/pull/7520) (Python)

When checking for runtime regressions, `/punchcard` executes `main` and the PR side by side in scratch worktrees instead of guessing from the diff, and saves the reproducer for `/punchcard:verify` ([full raw review](assets/demo-review.md)).

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/specimens/specimen-requests-dark.png">
    <img src="assets/specimens/specimen-requests-light.png" alt="Punchcard regression review on psf/requests#7520: executed main vs PR probe" width="880">
  </picture>
</p>

More real PRs — Rust contract ownership, Go parallel state, and a clean approval:

<details>
<summary><strong>🟠 tokio#8630 (Rust)</strong> — Split buffer-cleanup ownership contradicting UdpFramed's own doc comment</summary>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/specimens/specimen-tokio-dark.png">
    <img src="assets/specimens/specimen-tokio-light.png" alt="Punchcard design review on tokio-rs/tokio#8630" width="880">
  </picture>
</p>

*PR: [`tokio-rs/tokio#8630`](https://github.com/tokio-rs/tokio/pull/8630) · Read-only Rust contract and ownership check (~60 s).*

</details>

<details>
<summary><strong>🟠 tailscale#22359 (Go)</strong> — Parallel trust state beside magicsock's existing trust lever (2.5/3 vs /code-review 0/3)</summary>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/specimens/specimen-tailscale-dark.png">
    <img src="assets/specimens/specimen-tailscale-light.png" alt="Punchcard design review on tailscale/tailscale#22359" width="880">
  </picture>
</p>

*PR: [`tailscale/tailscale#22359`](https://github.com/tailscale/tailscale/pull/22359) · Caught 2.5/3 by `/punchcard:design`, 0/3 by `/code-review`.*

</details>

<details>
<summary><strong>🟢 traefik#14430 (Go · Clean PR)</strong> — Knows when to approve cleanly in ~25 s without inventing nits</summary>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/specimens/specimen-traefik-dark.png">
    <img src="assets/specimens/specimen-traefik-light.png" alt="Punchcard design review on traefik/traefik#14430: clean approval" width="880">
  </picture>
</p>

*PR: [`traefik/traefik#14430`](https://github.com/traefik/traefik/pull/14430) · 3/3 clean `🟢 Right shape.` approvals (~25 s); 0 fake wrong-shape verdicts across 120 scored runs.*

</details>

## The 30 classics

Every design finding cites the book behind the rule, so you debate Ousterhout, Fowler, or Kleppmann instead of a model’s mood. Behind the reviewer sits a 78-principle constitution distilled from 30 classic books across five shelves, with 15 explicit rulings in [`corpus/conflicts.md`](corpus/conflicts.md) wherever the authors contradict each other.

<p align="center">
  <img src="assets/corpus.png" alt="The 30 classic software engineering books in Punchcard’s corpus" width="880">
</p>

| Shelf | Classics |
|---|---|
| **I. Engineering canon (12)** | Ousterhout *A Philosophy of Software Design* · McConnell *Code Complete* · Thomas & Hunt *The Pragmatic Programmer* · Kernighan & Pike *The Practice of Programming* · Fowler *Refactoring* · Feathers *Working Effectively with Legacy Code* · Farley *Modern Software Engineering* · Winters et al. *Software Engineering at Google* · Seemann *Code That Fits in Your Head* · Hermans *The Programmer's Brain* · Martin *Clean Code* · Gamma et al. *Design Patterns* |
| **II. Local design & boundaries (6)** | Beck *Implementation Patterns* · Wirfs-Brock & McKean *Object Design* · Evans *Domain-Driven Design* · Fowler *Patterns of Enterprise Application Architecture* · Martin *Clean Architecture* · Fairbanks *Just Enough Software Architecture* |
| **III. Architecture & change (5)** | Richards & Ford *Fundamentals of Software Architecture* · Ford et al. *Software Architecture: The Hard Parts* · Ford, Parsons & Kua *Building Evolutionary Architectures* · Tornhill *Software Design X-Rays* · Spinellis *Code Reading* |
| **IV. Tests as proof (3)** | Beck *Test-Driven Development* · Freeman & Pryce *Growing Object-Oriented Software, Guided by Tests* · Khorikov *Unit Testing* |
| **V. Data, reliability & security (4)** | Kleppmann & Riccomini *Designing Data-Intensive Applications* · Nygard *Release It!* · Adkins et al. *Building Secure and Reliable Systems* · Johnsson, Deogun & Sawano *Secure by Design* |

Full ISBN shelf in [`CORPUS.md`](CORPUS.md), distillations in [`corpus/distillates/`](corpus/distillates/), constitution chapters in [`skills/punchcard/constitution/`](skills/punchcard/constitution/), and all 15 settled disagreements in [`corpus/conflicts.md`](corpus/conflicts.md).

## How it fits your workflow

Your working tree stays read-only throughout. `/punchcard:design` reads the diff without building or checking out anything; `/punchcard` isolates both branches in temporary worktrees, fences process-killing code, and sweeps everything up when it finishes.

| Command | What it does | When to run it |
|---|---|---|
| `/punchcard:design` | Read-only architecture audit across 5 lenses (~60 s, zero builds, zero worktrees). | First — before bad structure hardens. |
| `/punchcard` | Checks out `main` and your branch in scratch worktrees, runs reproducers side by side, and drops unproven claims. | Before opening or merging a PR. |
| `/punchcard:verify` | Re-runs saved probes plus a blind sibling input on fix commits. Hard-stops after 2 rounds so agents never loop forever. | After fixing findings. |
| `/punchcard:brief` | Pre-review orientation: PR claim, ASCII flow map, before/after invariants, and decision hunks. | Before reading someone else's PR. |
| `/punchcard:pr <url>` | Posts one coherent review to a GitHub PR or GitLab MR and updates it in place on re-run. | On open PRs or in CI. |

Every run opens with one explicit decision instead of a flat list of comments:

| Verdict | Meaning | Next step |
|---|---|---|
| 🟢 **Right shape.** / **Ship it.** | Nothing passed the gate. Structural checks or executed probes ran clean. | Merge / proceed |
| 🟡 **Notes** / **Ship with care.** | Sound overall; minor design debt worth closing. | Merge or follow up |
| 🟠 **Reshape <span>#</span>1** / **Ship after <span>#</span>1.** | Concrete structural hazard or proven blocker must close first. | Fix + `/punchcard:verify` |
| 🔴 **Wrong shape. Talk before more code.** | Wrong owning layer or approach fights the problem. | Stop and hand to a human |

## Measured

Benchmarked against Claude Code’s built-in `/code-review` on `claude-opus-5-5` (medium effort), scored blind by both Gemini 4 Neon XHigh and Claude Opus 5.5 Max across 620+ cold runs:

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/cards/card-benchmarks-dark.png">
    <img src="assets/cards/card-benchmarks-light.png" alt="Punchcard vs /code-review benchmark comparison on Opus 5.5" width="880">
  </picture>
</p>

Full raw reviews, sealed rubrics, caveats, cost numbers, and rejected experiments live in [`benchmarks/design-opus-5-5-2026-12.md`](benchmarks/design-opus-5-5-2026-12.md) and [`benchmarks/v2.0-opus-5-5-2026-12.md`](benchmarks/v2.0-opus-5-5-2026-12.md).

## Install

```bash
npx skills add Maksim-Burtsev/punchcard
```

Installs all three skills (`punchcard-design`, `punchcard`, `punchcard-brief`) into Claude Code, Codex, Gemini CLI, Cursor, Copilot, OpenCode, Windsurf, and any other Agent Skills harness. No API keys, no background daemon.

<details>
<summary><strong>Claude Code plugin, Gemini CLI, Codex, Cursor, Aider &amp; CI</strong></summary>

**Claude Code plugin** (registers `/punchcard`, `/punchcard:design`, `/punchcard:pr`, `/punchcard:verify`, `/punchcard:brief`):

```
/plugin marketplace add Maksim-Burtsev/punchcard
/plugin install punchcard@punchcard
```

**Gemini CLI:**

```bash
npx skills add Maksim-Burtsev/punchcard -a gemini-cli
# or as a Gemini extension:
gemini extensions install https://github.com/Maksim-Burtsev/punchcard
```

**Codex, Cursor, Copilot, OpenCode, Windsurf, Amp, Zed, Cline:**

```bash
npx skills add Maksim-Burtsev/punchcard -a codex   # or cursor, copilot, ...
```

Invoke as `$punchcard` in Codex, `/punchcard` elsewhere, or ask in plain words. Full manual setup, Aider flags, GitHub Actions, and GitLab CI configs live in [`docs/reference.md`](docs/reference.md).

</details>

## For agents

This README is written for humans. Coding agents and autonomous pipelines can read [`llms.txt`](llms.txt) for exact skill entrypoints, file-mode markers, `Next:` line contracts, and the bounded `AGENTS.md` review loop (detailed CI workflows and manual setup live in [`docs/reference.md`](docs/reference.md)).

## Contributing & License

Issues and pull requests are welcome. A link to a real PR where Punchcard missed a structural fault or fired a false alarm is the best bug report.

[MIT](LICENSE) · [CORPUS.md](CORPUS.md) · [conflicts.md](corpus/conflicts.md) · [benchmarks/](benchmarks/) · [docs/reference.md](docs/reference.md) · [CHANGELOG.md](CHANGELOG.md)
