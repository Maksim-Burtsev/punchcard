I reviewed commit `2948d24` (the only commit in the range) against the PR description. The repo has no `node_modules`, so nothing was executed: both findings come from reading the code, and the vitest and Vite sources were read to confirm each step.

## 🟡 Ship with care.

Nothing blocks the merge. #1 is a stale-module path that the new skip opens for runs with `isolate: false`, and it should be fixed in this PR. #2 asks whether one project's imports should decide which tests rerun in another project.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | Skipped stylesheets are no longer invalidated, so a reused worker reruns with the old CSS | `packages/vitest/src/node/watcher.ts:236` |
| 2 | 🔵 QUESTION | One project's JS import silences another project's stylesheet dependency | `packages/vitest/src/node/watcher.ts:203` |

---

### 🟡 1 · Skipped stylesheets are no longer invalidated, so a reused worker reruns with the old CSS

`packages/vitest/src/node/watcher.ts:236` · With `isolate: false` and CSS processing on, saving `button.ts` reruns `button.test.ts` against the `globals.css` module the worker evaluated before the edit.

The `return` in the importer walk at `packages/vitest/src/node/watcher.ts:236` does two things. It stops following the stylesheet to find tests to rerun, which is what the PR wants. It also stops the recursive call that used to add the stylesheet to `invalidates`:

```ts
          mod.importers.forEach((i) => {
            if (!i.file || (skipStylesheets && isCSSRequest(i.url))) {
              return // ← globals.css no longer reaches `this.invalidates.add(filepath)` (line 223)
            }
```

The worker clears modules from its cache only for the files in that list. The cache itself is created once per worker at `packages/vitest/src/runtime/workers/base.ts:22` and kept across runs. Here is `packages/vitest/src/runtime/workers/base.ts:153`:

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

When `isolate` is false, the pool reuses the same worker for the next run (`packages/vitest/src/node/pools/pool.ts:245`):

```ts
    if (task.isolate === false) {
      const index = this.sharedRunners.findIndex((runner) => isEqualRunner(runner, task))
```

On the server, Vite discards the stylesheet's compiled result transitively, because `invalidateModule` walks up to importers. Vitest's own worker cache does not. The setup file's `import './globals.css'` is therefore served from that cache, without the rule the edit just generated. The PR description accepts that `card.test.ts` no longer reruns. This is a different problem: the test that does rerun sees stale styles.

> 🔧 **Fix:** a stylesheet that is skipped for rerun purposes still goes into `invalidates`, so any worker that reruns gets fresh CSS. Tests that import only the stylesheet should still not rerun.

---

### 🔵 2 · One project's JS import silences another project's stylesheet dependency

`packages/vitest/src/node/watcher.ts:203` · `skipStylesheets` is computed once across every project, then applied to each project in the loop below. A project where the file is reachable only through its stylesheet loses its rerun if some other project imports the file from JS.

The check at `packages/vitest/src/node/watcher.ts:203`:

```ts
    const skipStylesheets =
      !isCSSRequest(filepath) &&
      projects.some((project) => {
```

The new test at `test/e2e/test/watch/file-watching.test.ts:146` locks this in. In the `styled` project, `math.ts` is reachable only through `styles.css`. Only the `unit` project imports it from JS, and the test expects `1 passed`:

```ts
      'math.test.ts': mathTestTs,
      // separate config files, so the projects don't share a Vite server
      'vitest.config.ts': {
        test: { projects: ['./vitest.styled.config.ts', './vitest.unit.config.ts'] },
      },
```

In a single project, the PR's own table says a file that is "imported nowhere" still reruns the stylesheet's tests. Here, whether that applies to one project depends on what an unrelated project imports. The description's trade-off section does not cover this multi-project case.

> 🔧 **Fix:** either compute the skip per project, so each project keeps the single-project behaviour from the PR's table, or state in the description that one project's imports affect reruns in other projects.

---

I removed the scratch worktrees I created; `git worktree list` shows only the original checkout.
