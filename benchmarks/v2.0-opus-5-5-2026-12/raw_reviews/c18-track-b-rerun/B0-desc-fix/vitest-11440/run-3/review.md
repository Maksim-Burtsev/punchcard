## 🟢 Ship it.

Nothing blocks this merge. The new tests were checked only by reading the code: there was no `node_modules` and no network access, so nothing was run.

What this change does, verified:

- [x] `skipStylesheets` is recalculated on every recursive call of `handleFileChanged` (`packages/vitest/src/node/watcher.ts:203`). So a component reached through a barrel file, like `button.ts` → `index.ts` → test, also skips the stylesheet's edge at each level that has a non-stylesheet importer.
- [x] Two cases still rerun every test that imports the stylesheet: saving a stylesheet itself (`!isCSSRequest(filepath)` fails), and saving a file that only a stylesheet depends on (no non-CSS importer exists). The `tokens.json` and `base.css` tests cover these two cases.
- [x] The first two new tests detect a revert. Each fixture has two test files with one test each, so the first run prints `2 passed`, and `1 passed` can only appear after a rerun of a single file. Other tests in this file already rely on the same check (comment at `test/e2e/test/watch/file-watching.test.ts:39`).
- [x] The skip is decided across all projects and environments on purpose, and the second test pins that: when another project imports `math.ts` from code, the `styled` project's stylesheet path no longer causes a rerun.
- [x] `isCSSRequest` is the same check Vitest already uses elsewhere for this question (`packages/browser/src/node/index.ts:398`, `packages/coverage-istanbul/src/provider.ts:67`).
