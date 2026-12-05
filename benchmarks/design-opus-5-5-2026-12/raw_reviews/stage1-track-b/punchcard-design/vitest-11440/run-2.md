## 🔴 Wrong shape. Talk before more code.

Don't merge this yet. The maintainers need to decide whether Vitest's watcher should stop following stylesheet dependencies by default, or whether users should opt in to that.

### 🔴 1 · The shared watcher drops real stylesheet dependencies to work around Tailwind's source scanning

`packages/vitest/src/node/watcher.ts:203` · *Principle:* **Fix the fault, not the symptom** — Steve McConnell (*Code Complete*), Mark Seemann (*Code That Fits in Your Head*).

The cost lands on browser-mode users who rely on styles. If a stylesheet really changes because of a source file, any test that depends only on that stylesheet now silently stops rerunning. The PR's own trade-off admits this: adding `bg-red-500` changes `globals.css`, but `card.test.ts` doesn't rerun.

The new check sits in `handleFileChanged`, the one dependency walk every project and environment goes through. It decides by file extension, so it applies to any CSS pipeline, not just Tailwind. It also only drops stylesheet edges when the saved file has a non-CSS importer. That condition is really a stand-in for "this file is a Tailwind-scanned source," which makes it a guard shaped to fit the reported case. From `packages/vitest/src/node/watcher.ts:203-236`:

```ts
const skipStylesheets =
  !isCSSRequest(filepath) &&                                   // ← keyed to the file type in the bug report
  projects.some((project) => {
    return project._getViteEnvironments().some(({ moduleGraph }) => {
      return Array.from(moduleGraph.getModulesByFile(filepath) || []).some((mod) => {
        return Array.from(mod.importers).some((importer) => !isCSSRequest(importer.url))
      })
    })
  })
...
            if (!i.file || (skipStylesheets && isCSSRequest(i.url))) {   // ← real graph edge thrown away
```

This contradicts the rest of the codebase, which says CSS output matters in browser mode. That's the mode the reporter's 66 test files run in. From `packages/vitest/src/node/config/resolveConfig.ts:818-820`:

```ts
  if (resolved.browser.enabled) {
    // browser mode renders real CSS in the page
    resolved.css = true
  }
```

There's already a user-controlled way to skip the module-graph walk for chosen sources. When a `watchTriggerPatterns` entry matches, `handleFileChanged` never runs (`packages/vitest/src/node/watcher.ts:88-95`):

```ts
    const testFiles = this.getTestFilesFromWatcherTrigger(id)
    if (testFiles) {
      this.scheduleRerun(id)
    } else {
      const needsRerun = this.handleFileChanged(id)
```

The PR calls this a "known trade-off", but that doesn't excuse it. It changes default rerun behavior for every user, with no docs and no way to opt out, to absorb one plugin's choice to register scanned sources as watch dependencies.

> 🧭 **Alternative:** Delete `skipStylesheets` and keep `handleFileChanged` true to the module graph. Then pick one of these:
> - **Document a recipe:** show Tailwind users how to map `src/**/*.ts` to their own tests with `watchTriggerPatterns`.
> - **Add an opt-in setting:** a root-level option next to `forceRerunTriggers` and `watchTriggerPatterns`, off by default, documented under `docs/config/`.
> - **Report upstream:** raise it with the Tailwind Vite plugin, since it's what turns "files scanned for class names" into dependency edges.
>
> Whatever you choose, keep these working:
> - Changing `theme.css` or the `@config` file still reruns every test that imports the stylesheet.
> - By default, a source file that changes CSS output still reruns tests that depend only on that CSS.

Out of lens (verify with /punchcard): `skipStylesheets` is computed once across all projects (`packages/vitest/src/node/watcher.ts:205`) but applied in each project's loop. If the file has a non-CSS importer in project A, its stylesheet edges in project B are dropped too, even when B reaches the file only through a stylesheet.