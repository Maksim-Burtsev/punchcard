Diff read and the consumers traced; nothing passed the gate, so here is the review.

## 🟢 Ship it.

Nothing here needs to change before merge: the fix is a narrow, documented change to how the watcher walks importers, and the new tests check both the narrowed case and the cases that must still rerun everything.

What this change does, verified:

- [x] The skip only applies when the saved file is not a stylesheet and at least one non-stylesheet module imports it (`packages/vitest/src/node/watcher.ts:203`). A file that only a stylesheet depends on, like `tokens.json`, still reaches the stylesheet's importers. So does a `.css` file, whether a test imports it directly or another stylesheet `@import`s it.
- [x] The skip is worked out again at each level of the recursive `handleFileChanged` walk, so a helper imported by a component and also scanned by the stylesheet is followed through the component. It is never followed out through the stylesheet.
- [x] When a single file maps to several modules, the per-importer check still follows import edges. For example, a Vue SFC's `?vue&type=style…lang.css` submodule has its own `.vue` module as a non-CSS importer, so it is still followed. Only edges whose importer URL is a CSS request are dropped.
- [x] `isCSSRequest` is the same Vite helper the codebase already uses for this check (re-exported in `packages/vitest/src/public/node.ts:205`, used by coverage-istanbul and browser). The four new e2e cases follow the file's existing pattern: a fixture with two test files, where waiting for "1 passed" proves that only one file reran.
- [x] Two behaviours are deliberate and stated in the PR description's trade-off section and pinned by the second new test: the project-wide decision (a file imported anywhere skips stylesheet edges in every project), and leaving stylesheet-only tests unrerun when a class is added.

I read the code but ran nothing. No tests or main-vs-PR comparisons were run, and no scratch worktrees were created, so there was nothing to clean up.
