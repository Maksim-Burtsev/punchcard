## 🟡 Ship with care.

Nothing here blocks the merge. #1 can make a save rerun no tests at all instead of fewer, and it is worth closing in this PR together with the tests in #2. Nothing was run, because no dependencies are installed; every claim below comes from reading the code.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | A save can now rerun nothing when the non-stylesheet importer leads to no test | `packages/vitest/src/node/watcher.ts:203` |
| 2 | 🟡 DESIGN | The second documented trade-off and the zero-rerun case have no test | `test/e2e/test/watch/file-watching.test.ts` |

---

### 🟡 1 · A save can now rerun nothing when the non-stylesheet importer leads to no test

`packages/vitest/src/node/watcher.ts:203` · Any non-stylesheet importer of the saved file turns off the stylesheet edges, even an importer that leads to no test, so the tests that depended on the file only through a stylesheet silently stop rerunning.

Before walking anything, the diff decides to skip stylesheet edges. Its only question is whether a non-CSS importer exists in any project or any environment:

```ts
    const skipStylesheets =
      !isCSSRequest(filepath) &&
      projects.some((project) => {
        return project._getViteEnvironments().some(({ moduleGraph }) => { // ← every environment, including __vitest__
          return Array.from(moduleGraph.getModulesByFile(filepath) || []).some((mod) => {
            return Array.from(mod.importers).some((importer) => !isCSSRequest(importer.url)) // ← "exists", not "reaches a test"
          })
        })
      })
```

That set of environments, from `packages/vitest/src/node/project.ts:438`, includes the internal `__vitest__` environment, which the project's own runner is built on (`project.ts:107`):

```ts
  public _getViteEnvironments(): DevEnvironment[] {
    return Object.values(this.vite.environments || {})
  }
```

Global setup files, custom reporters and `vitest.import()` load their modules through that runner. For example, `packages/vitest/src/node/globalSetup.ts:20`:

```ts
  const m = await runner.import(file)
```

Take a `theme.ts` that `globalSetup.ts` imports and that a Tailwind or PostCSS stylesheet imported by the tests also depends on. Saving `theme.ts` now sets `skipStylesheets`, so the edge at `watcher.ts:236` drops the stylesheet. The only remaining walk goes to `globalSetup.ts`, which has no importers and is not a test, so `handleFileChanged` returns false and no test reruns. On the base commit the walk went through the stylesheet and reran every test that imports it.

The PR's trade-off says such a file "reruns only the tests that import it". In this case no test imports it, so the result is zero reruns, not fewer. The skip is decided by whether a non-stylesheet importer exists, not by whether walking it actually reruns a test. The cross-project behavior pinned by the second new test also comes from this decision; there the other project's test does rerun, so that case is fine.

> 🔧 **Fix:** skip stylesheet edges only when walking the non-stylesheet importers actually schedules a rerun. All four new e2e expectations and the issue's `button.ts` case must keep their current results.

---

### 🟡 2 · The second documented trade-off and the zero-rerun case have no test

The `packages/vitest/src/node/watcher.ts` change is covered by four e2e cases. The first two go red when the change is reverted; the last two guard against skipping too much. No test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| A file the stylesheet depends on is also imported by a test (the PR's "Tailwind config imported by a test" trade-off) | `math.test.ts` adds `import './tokens.json'`; edit `tokens.json` | only `math.test.ts` reruns |
| The only non-stylesheet importer reaches no test (#1) | `globalSetup` imports `math.ts`, `math.test.ts` imports only `styles.css`; edit `math.ts` | the tests importing `styles.css` still rerun |
| A test imports the stylesheet with a query | `example.test.ts` imports `./styles.css?inline`, `math.test.ts` imports `math.ts`; edit `math.ts` | the rerun set matches whatever behavior the PR intends for query imports, and the test states it |

> 🔧 **Fix:** each row gets a test whose expected rerun set is stated explicitly. The four added cases keep their current expectations.

Out of scope, but look at this: `invalidateFile` at `packages/vitest/src/node/core.ts:1591` clears the on-disk module cache only for the saved file, not for stylesheets that depend on it. That was already true before this change.
