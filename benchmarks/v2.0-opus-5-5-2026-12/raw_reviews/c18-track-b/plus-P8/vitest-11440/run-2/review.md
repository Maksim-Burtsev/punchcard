## 🟢 Ship it.

Nothing in this change needs fixing before merge. I couldn't run anything: the repo has no `node_modules` and network access was off. Every item below was checked by reading the code.

What this change does, verified:

- [x] The new skip in `packages/vitest/src/node/watcher.ts:203-210` applies only in one case: the saved file is not a stylesheet, and at least one of its importers is not a stylesheet. A file that only a stylesheet depends on (`tokens.json`) still reaches the stylesheet's tests. So does a saved stylesheet (`base.css`).
- [x] Skipped stylesheets are no longer added to `watcher.invalidates`. No test ends up with stale CSS because of that:
  - Browser mode never reads that list; `packages/browser/src/client/tester/state.ts:25` hard-codes `invalidates: []`.
  - Isolated workers reset their modules before every file.
  - A non-isolated worker is shut down between watch reruns.
- [x] Each of the four new e2e cases covers a different branch: the skip in one project, the skip across two projects, a file only a stylesheet depends on, and an edited stylesheet that is imported both by a test and by another stylesheet.
  - Cases 1 and 2 wait for `1 passed`. The fixture has two test files, so the first run prints `2 passed (2)` and can't match early. A rerun of only the importing test is the only way to get `1 passed`.
- [x] `isCSSRequest` is Vite's own check. Vitest already re-exports it (`packages/vitest/src/public/node.ts:205`), and the browser and coverage packages already use it. This adds no new way of deciding what counts as a stylesheet.

The behaviors the description lists as trade-offs (Tailwind class changes, files that configure the stylesheet, other projects in the same run) were not raised again.
