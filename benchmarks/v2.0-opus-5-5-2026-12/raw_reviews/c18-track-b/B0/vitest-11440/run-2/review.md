## 🟢 Ship it.

Nothing here blocks the merge. The repository has no `node_modules`, so I checked everything below by reading the code; I did not run any of it.

What this change does, verified:

- [x] The new check in `packages/vitest/src/node/watcher.ts:203` only applies when the saved file is not a stylesheet and has an importer that isn't one. The edge it skips at `watcher.ts:236` is limited to importers that are stylesheets. A Tailwind source imported nowhere, and a stylesheet `@import`ed by another stylesheet, still reach every test, as the description says.
- [x] It uses Vite's `isCSSRequest`, the same CSS check `packages/browser` and `coverage-istanbul` already use. That check also covers Vue and Svelte style blocks (`…&lang.css`), so they count as stylesheet importers.
- [x] The server still rebuilds the stylesheet. Line 87 calls `vitest.invalidateFile`, and Vite's `invalidateModule` passes the invalidation up to the stylesheet (Vite 7.3 source). Skipping the stylesheet only changes which tests rerun; it doesn't leave stale compiled CSS on the server.
- [x] Each part of the new condition is pinned by a test:
  - Removing the not-a-stylesheet check breaks the `base.css` case.
  - Always skipping stylesheets breaks the `tokens.json` case.
  - Making the decision per project instead of across all projects breaks the two-project case.
- [x] The new tests follow the existing pattern in `test/e2e/test/watch/file-watching.test.ts`: an inline fixture, a two-file setup, and a wait for `"1 passed"`. A PostCSS `dependency` message stands in for Tailwind, so the tests don't need Tailwind installed.
