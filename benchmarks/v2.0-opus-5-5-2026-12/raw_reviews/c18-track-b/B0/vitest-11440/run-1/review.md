## 🟡 Ship with care.

Nothing here blocks the merge. #1 is a cache-freshness regression that only shows up in non-isolated runs. #2 asks for tests that pin which file reran and the trade-off the description promises. Nothing was executed because the checkout has no `node_modules`, so every claim below comes from reading the code.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | Pruning the rerun walk also stops the worker from forgetting the old stylesheet | `packages/vitest/src/node/watcher.ts:236` |
| 2 | 🟡 DESIGN | The new tests don't say which file reran, and the stated trade-off has no test | `test/e2e/test/watch/file-watching.test.ts` |

---

### 🟡 1 · Pruning the rerun walk also stops the worker from forgetting the old stylesheet

`packages/vitest/src/node/watcher.ts:236` · In a non-isolated run with `css` enabled, the test that does rerun gets the stylesheet it evaluated before the edit.

`handleFileChanged` makes two decisions in one walk: which tests rerun, and which files go into `this.invalidates` for the workers to evict. The diff prunes the stylesheet edge for both decisions, though it only meant to prune the first. This is the new filter in the importer loop:

```ts
mod.importers.forEach((i) => {
  if (!i.file || (skipStylesheets && isCSSRequest(i.url))) {   // ← globals.css is never visited
    return
  }

  const needsRerun = this.handleFileChanged(i.file)
```

Before this change, visiting `globals.css` ran `this.invalidates.add(filepath)` at `watcher.ts:223`. Now nothing adds it. `core.ts:1062` passes that set to the run unchanged. The worker evicts only the files listed there plus the test files themselves, at `packages/vitest/src/runtime/workers/base.ts:153`:

```ts
  if (ctx.invalidates) {
    ctx.invalidates.forEach((filepath) => {
      const modules = state.evaluatedModules.fileToModulesMap.get(filepath) || []
      modules.forEach((module) => {
        state.evaluatedModules.invalidateModule(module)
      })
    })
  }
```

`evaluatedModules` is module-level in `base.ts`, and `isolate: false` runners are reused from `sharedRunners` (`pools/pool.ts:245`). Take the PR's own example: `button.test.ts` reruns after `bg-red-500` is added to `button.ts`, but it still reads the `globals.css` that `setup.ts` evaluated before the edit, without the new rule. That stays true until the worker restarts.

> 🔧 **Fix:** pruning the stylesheet edge should change only which tests rerun. A stylesheet whose dependency changed must still be evicted from reused workers, and the isolated default must keep its current behaviour.

---

### 🟡 2 · The new tests don't say which file reran, and the stated trade-off has no test

`test/e2e/test/watch/file-watching.test.ts` changes, and these cases have no test:

| Case | Input | Expected |
|---|---|---|
| The *right* single file reruns | The first two new tests edit `math.ts`, then wait only for `RERUN  ../math.ts` and `1 passed` | Output names `math.test.ts`, and `example.test.ts` does not appear after the reset. As written, the tests would also pass if only `example.test.ts` reran. |
| A stylesheet dependency that a test also imports (the description's second trade-off) | `tokens.json` imported by `math.test.ts` and listed as a dependency of `styles.css`. Edit `tokens.json`. | Only `math.test.ts` reruns |
| A stale stylesheet in a reused worker (#1) | `isolate: false`, `css: true`, a test that asserts on stylesheet output. Edit a source the stylesheet depends on. | The rerun sees the updated stylesheet |

> 🔧 **Fix:** each row needs a test that goes red with the change reverted or broken. The four new cases should keep passing.

---

- **Not reviewed for scope:** the watcher uses Vite's `isCSSRequest`, which accepts `.sss`. Vitest's `isCSS` in `plugins/cssEnabler.ts:12` does not, so the two disagree only on `.sss` files.
- **Settled, not raised:** skipping is decided across all projects, so a project whose only link to the file is the stylesheet doesn't rerun. The new multi-project test asserts this on purpose.
