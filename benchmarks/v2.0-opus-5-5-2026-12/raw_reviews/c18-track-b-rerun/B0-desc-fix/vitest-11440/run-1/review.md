## 🟡 Ship with care.

Nothing here blocks the merge. Finding #1 is about scope: whether one project's tests rerun now depends on what a different project imports. Settle that in this PR before more watcher heuristics are built on top of it.

### 🟡 1 · A stylesheet dependency is skipped in every project because some other project imports the file

`packages/vitest/src/node/watcher.ts:203` · In a multi-project workspace, a project whose tests reach the saved file only through its stylesheet no longer reruns when any other project imports that file as a module.

The diff decides once, before the per-project loop, by scanning every project and every environment for a non-stylesheet importer:

```ts
const skipStylesheets =
  !isCSSRequest(filepath) &&
  projects.some((project) => {   // ← any project, any environment
    return project._getViteEnvironments().some(({ moduleGraph }) => {
      return Array.from(moduleGraph.getModulesByFile(filepath) || []).some((mod) => {
        return Array.from(mod.importers).some((importer) => !isCSSRequest(importer.url))
```

The per-project walk further down then applies that single global flag to each project's own importers, at `packages/vitest/src/node/watcher.ts:236`:

```ts
if (!i.file || (skipStylesheets && isCSSRequest(i.url))) {   // ← flag computed from other projects
  return
}
```

The new e2e test at `test/e2e/test/watch/file-watching.test.ts:142` locks this in. `math.ts` reaches the `styled` project's `example.test.ts` only through `styles.css`, and it is imported directly only in the `unit` project. Saving `math.ts` is expected to rerun only `math.test.ts`. Inside the `styled` project, `math.ts` is in exactly the position the description's `README.md` row covers ("imported nowhere → both test files"), yet it now gets no rerun. The only reason is an import in a project with a separate Vite server.

The same shape causes a second problem. The flag checks that a module importer *exists*, not that following it actually triggered a rerun. If the only non-stylesheet importer reaches no test, the stylesheet path is skipped anyway and the save reruns nothing.

The description never mentions projects, so this may be a deliberate choice. If it is, the description should say so. If not, the rule needs narrowing.

> 🔧 **Fix:** Skip a project's stylesheet path for the saved file only when that same project's non-stylesheet importers actually trigger a rerun. The four single-project cases in the table should keep their current results.

---

Not run: there is no `node_modules` here and installing would need the network, so I traced the watcher and the e2e cases by reading. I created no scratch worktrees, so there was nothing to clean up.
