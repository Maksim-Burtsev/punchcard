## 🟢 Ship it.

Nothing here blocks the merge. I checked all of it by reading the code: no `node_modules` were installed, so none of the tests were run.

What this change does, verified:

- [x] The rule is checked for the changed file and nothing else. `skipStylesheets` in `packages/vitest/src/node/watcher.ts:203` is false when the saved file is itself CSS (`!isCSSRequest(filepath)`). Saving `.css` or `.scss` files, CSS modules, and `?inline` or `?url` imports still walks every importer, as it did before.
- [x] The rule is computed again for each file the watcher visits on its way up the import graph. So a stylesheet that a test imports, like `base.css` in the fourth new test, still reruns every test that reaches it through another stylesheet.
- [x] Skipping the stylesheet edge also means the stylesheet no longer goes into `watcher.invalidates`. That causes no stale CSS:
  - Node workers are stopped when their queue empties at the end of each run (`node/pools/pool.ts`), so no worker keeps an old stylesheet into the next run.
  - Browser mode doesn't use `invalidates` at all (`browser/src/client/tester/state.ts:25`).
- [x] When one project imports the file from code, other projects no longer rerun through their stylesheet edges. The second new e2e test asserts exactly this, so it is a deliberate choice and not a leak.
- [x] Reverting the `watcher.ts` change should make the first two new tests time out. Each waits for `1 passed`, which a rerun of both files (`2 passed`) never prints. The other two tests cover cases that must keep rerunning both files: a file only the stylesheet depends on, and a stylesheet imported directly by a test.

Out of scope, but worth knowing: in some setups a saved file now reruns nothing, where before it reran the stylesheet's tests. This happens when the file's only importers from code are modules no test reaches, such as a `globalSetup` file or untested files that coverage has transformed. The description's rule ("something other than a stylesheet imports it") allows this, but it is a step beyond the trade-offs the description lists.
