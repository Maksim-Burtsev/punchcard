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

Every example below comes from a real 2026 open-source pull request. Code comes first (`🔴 NOW IN PR` → `🟢 TARGET SHAPE`), backed by the principle it broke:

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/specimens/specimen-pytest-dark.png">
    <img src="assets/specimens/specimen-pytest-light.png" alt="GitHub PR review on pytest#14881" width="880">
  </picture>
</p>

*PR: [`pytest-dev/pytest#14881`](https://github.com/pytest-dev/pytest/pull/14881) · Caught 3/3 by `/punchcard:design`, 0/3 by `/code-review`.*

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/specimens/specimen-tailscale-dark.png">
    <img src="assets/specimens/specimen-tailscale-light.png" alt="GitHub PR review on tailscale#22359" width="880">
  </picture>
</p>

*PR: [`tailscale/tailscale#22359`](https://github.com/tailscale/tailscale/pull/22359) · Caught 2.5/3 by `/punchcard:design`, 0/3 by `/code-review`.*

More real PRs across languages:

<details>
<summary><strong>🟠 tokio#8630 (Rust)</strong> — Datagram-discard ownership split between LengthDelimitedCodec::decode_eof and UdpFramed::poll_next, contradicting the doc contract.</summary>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/specimens/specimen-tokio-dark.png">
    <img src="assets/specimens/specimen-tokio-light.png" alt="GitHub PR review on tokio#8630" width="880">
  </picture>
</p>

*PR: [`tokio-rs/tokio#8630`](https://github.com/tokio-rs/tokio/pull/8630) · Read-only ownership and contract check in ~60s.*

</details>

<details>
<summary><strong>🔴 vitest#11440 (TypeScript)</strong> — Core file watcher drops real Vite stylesheet edges to work around Tailwind, and lets one project mute another.</summary>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/specimens/specimen-vitest-dark.png">
    <img src="assets/specimens/specimen-vitest-light.png" alt="GitHub PR review on vitest#11440" width="880">
  </picture>
</p>

*PR: [`vitest-dev/vitest#11440`](https://github.com/vitest-dev/vitest/pull/11440) · Hard stop (`Next: stop — hand to a human.`).*

</details>

<details>
<summary><strong>🟢 traefik#14430 (Go · Clean PR)</strong> — Knows when to say yes: clean CA refactor cleared 3/3 in ~25s with zero false alarms.</summary>

#### [`traefik/traefik#14430`](https://github.com/traefik/traefik/pull/14430) (Go) — 🟢 Right shape.

A useful reviewer approves clean code instead of hunting for complaints. On this merged CA refactor, `/punchcard:design` returned `🟢 Right shape.` in 3 of 3 cold runs (~25 s):

| Check | Assessment | Location |
|---|---|---|
| 🟢 **Owning layer** | File provider stops dropping unreadable CA entries; TLS builders keep missing-file policy | `pkg/provider/file/file.go:243` |
| 🟢 **Single home** | Both CA loops call one private `readCA` helper with zero new public types | `pkg/provider/file/file.go:303` |
| 🟢 **Scope** | Single-hat diff touching CA loading only; sibling cert and key reads untouched | `pkg/provider/file/file.go` |

</details>

<details>
<summary><strong>🟠 requests#7520 (Python · /punchcard)</strong> — Executed main vs PR in scratch worktrees: stray quote swallows every later Link header entry.</summary>

#### [`psf/requests#7520`](https://github.com/psf/requests/pull/7520) (Python, `/punchcard`) — 🟠 Ship after <span>#</span>1

When you run `/punchcard`, it checks out `main` and your branch in scratch worktrees, executes a reproducer against both, and drops any claim it cannot prove:

```python
# 🔴 EXECUTED PROBE — main vs PR on parse_header_links()
# main
>>> parse_header_links('<https://x/a"b>; rel="next", <https://x/c>; rel="last"')
[{'url': 'https://x/a"b', 'rel': 'next'}, {'url': 'https://x/c', 'rel': 'last'}]

# this PR
>>> parse_header_links('<https://x/a"b>; rel="next", <https://x/c>; rel="last"')
[{'url': 'https://x/a"b', 'rel': 'last'}]   # ← next entry silently swallowed
```

*Card 2 also caught the duplicated quote/escape state machine across two helpers so the fix only has to happen once. Full raw review: [`assets/demo-review.md`](assets/demo-review.md).*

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
