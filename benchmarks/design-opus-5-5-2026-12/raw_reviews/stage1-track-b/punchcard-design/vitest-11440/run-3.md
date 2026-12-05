## 🟠 Reshape #1 before merge.

Move the "stylesheet dependencies don't trigger reruns" rule out of the graph-shape guess in the watcher and make it an explicit setting, configured per project, then re-run `/punchcard`.

### 🟠 1 · The watcher guesses a file's role from importers in every project and silently drops real stylesheet dependencies

`packages/vitest/src/node/watcher.ts:203` · *Principle:* **Observable behavior is part of the contract** — Titus Winters, Tom Manshreck & Hyrum Wright (*Software Engineering at Google*), Dave Thomas & Andy Hunt (*The Pragmatic Programmer*).

Anyone who turned on CSS processing and tests styles pays for this. The PR's own trade-off says so: after adding `bg-red-500` to `button.ts`, the tests that use the generated stylesheet stop rerunning, and nothing in the config or docs tells them about it.

The rule doesn't check whether a dependency affects test results. It checks whether some other module, in any project, also imports the file. So whether project A's tests rerun now depends on what project B's separate Vite server has imported. The second new e2e case relies on exactly this: `styled` is skipped only because `unit` imports `math.ts`. With no other importer, the edge is followed (the `tokens.json` case).

The rule is set across all projects at `watcher.ts:203`, then applied inside each project's loop at `watcher.ts:236`:

```ts
const skipStylesheets =
  !isCSSRequest(filepath) &&
  projects.some((project) => {                       // ← union over every project's graph
    return project._getViteEnvironments().some(({ moduleGraph }) => {
      return Array.from(moduleGraph.getModulesByFile(filepath) || []).some((mod) => {
        return Array.from(mod.importers).some((importer) => !isCSSRequest(importer.url))
      })
    })
  })
...
            if (!i.file || (skipStylesheets && isCSSRequest(i.url))) {   // ← drops a real dependency edge
```

Vitest already has a user-facing place where it decides whether stylesheets matter to a project. `packages/vitest/src/node/types/config.ts:680` documents the `css` option as "Indicates if CSS files should be processed", and `plugins/cssEnabler.ts:37` (`shouldProcessCSS`) applies it per project. Rerun selection also already has explicit settings: `forceRerunTriggers` / `watchTriggerPatterns` at `config.ts:510-516`.

> 🧭 **Alternative:** Make this an explicit, documented setting that each project reads from its own config. For example, add a flag under the existing `test.css` options saying stylesheet dependencies (files a stylesheet depends on but doesn't `@import`) don't trigger reruns. Turn it on when you want the Tailwind behavior. Then evaluate it inside the `for (const project of projects)` loop, so the decision uses only that project's settings and edges, not the union of every project's graph. Keep the cases that must still work: an `@import`ed stylesheet (`theme.css`/`base.css`), a stylesheet config file (`@config`), and files that only a stylesheet depends on all still rerun the stylesheet's importers.

---

The other lenses found nothing that survived the gate:
- **No new abstractions:** the change is a few lines added to the existing method.
- **No duplicate CSS detection:** using Vite's `isCSSRequest` matches what `packages/browser` and `coverage-istanbul` already use.
- **Nothing that grows:** no cache or state that accumulates.
- **Clean change shape:** one behavior change plus e2e tests, with no restructuring mixed in.