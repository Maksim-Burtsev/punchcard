## 🔴 Wrong shape. Talk before more code.

Maintainers need to decide whether the generic watcher should knowingly skip real dependency edges for every user before this heuristic merges. If they don't want that as the default, move the narrowing into an explicit, opt-in rule.

---

### 🔴 1 · Generic watcher silently drops real stylesheet edges for every project to work around Tailwind's broad scanning

`packages/vitest/src/node/watcher.ts:203` · *Principle:* **Fix the fault, not the symptom** — Steve McConnell (*Code Complete*), Mark Seemann (*Code That Fits in Your Head*).

`handleFileChanged` is how Vitest works out which tests a changed file affects, for every user and every project. This change makes it skip a correct edge (`button.ts` → `globals.css`) whenever any non-CSS module imports the file. The cost lands on tests that read stylesheet output. The description admits the case itself: adding `bg-red-500` to `button.ts` changes `globals.css`, yet `card.test.ts` no longer reruns. That hits browser-mode tests that check styles or screenshots, and it hits any PostCSS/Sass setup that pulls in a JS/TS file. The edge Tailwind registers is accurate. The issue is the cost of following it, not a wrong edge, so the change makes invalidation lossy instead of fixing a fault.

The heuristic also checks every project at once and then applies the result to each project's own graph. In `watcher.ts:203-211`, an importer in project "unit" decides whether project "styled" follows its own stylesheet edge. Your second new e2e test locks that cross-project behaviour in.

```ts
// packages/vitest/src/node/watcher.ts:203
const skipStylesheets =
  !isCSSRequest(filepath) &&
  projects.some((project) => {            // ← checks every project's graph…
    return project._getViteEnvironments().some(({ moduleGraph }) => {
      return Array.from(moduleGraph.getModulesByFile(filepath) || []).some((mod) => {
        return Array.from(mod.importers).some((importer) => !isCSSRequest(importer.url))
      })
    })
  })
// packages/vitest/src/node/watcher.ts:236
if (!i.file || (skipStylesheets && isCSSRequest(i.url))) {   // ← …then drops CSS edges in each project
```

The watcher already has a user-owned way to narrow reruns. When a `watchTriggerPatterns` entry matches, the file's tests are scheduled and the module-graph walk is skipped (`packages/vitest/src/node/watcher.ts:88`):

```ts
const testFiles = this.getTestFilesFromWatcherTrigger(id)
if (testFiles) {
  this.scheduleRerun(id)                  // ← explicit mapping wins; graph walk skipped
} else {
  const needsRerun = this.handleFileChanged(id)
```

> 🧭 **Alternative:** Keep the default graph walk exact: delete `skipStylesheets` and the extra check at `watcher.ts:236`. If maintainers want a built-in shortcut, make it an explicit, documented option next to `forceRerunTriggers` / `watchTriggerPatterns` in `packages/vitest/src/node/types/config.ts:510-516`. That option should name which stylesheet edges to skip and decide per project, using only that project's own `moduleGraph`. Until then, Tailwind users can already map sources to their tests with `watchTriggerPatterns`. Changes to `.css` files, `@import`ed stylesheets and files imported only by stylesheets must still rerun every importing test, as they do today.

---

Steps 1–5 of the review method ran on the diff. Here are the four other checks, none of which produced a finding:

- **New abstractions:** the change adds none.
- **Duplicated mechanisms:** the new `isCSSRequest` import comes from `vite`, which the repo already re-exports (`packages/vitest/src/public/node.ts:205`).
- **Caching or growing state:** the change adds none.
- **Change shape:** the diff is one behaviour change plus e2e tests, with no restructuring mixed in.