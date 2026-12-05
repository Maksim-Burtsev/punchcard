## 🟢 Right shape.

No structural changes are needed, so this can go to `/punchcard` for the runtime and correctness pass.

- **The fix is in the layer that decides what reruns, and the module graph is left alone.** The change only stops the watcher from walking certain importer edges (`packages/vitest/src/node/watcher.ts:201-211`, and the guard at `packages/vitest/src/node/watcher.ts:236`). It doesn't remove the stylesheet-to-source edge that the Tailwind plugin records in Vite's module graph, so anything else that reads the graph still sees the full dependency information. The thing that fails is the watcher treating every importer edge as a runtime import, and the fix lands in the watcher.
- **The rule depends on the file type, not on Tailwind.** The predicate uses Vite's `isCSSRequest` (`watcher.ts:7`). Vitest already re-exports that function from `vite` (`packages/vitest/src/public/node.ts:205`), and other code already uses it: `packages/coverage-istanbul/src/provider.ts:67` and `packages/browser/src/node/index.ts:398`. There is no hand-written extension list and no check for a particular plugin.
- **The other dependency routes still work as before.**
  - Saving a stylesheet still follows its importers: the `!isCSSRequest(filepath)` check at `watcher.ts:204` handles the `@import` case.
  - A file whose only importers are stylesheets is also still followed. `skipStylesheets` stays false when there is no non-stylesheet importer (`watcher.ts:208`), which covers the `@config` and README rows in the description's table.
- **No new state.** `skipStylesheets` is a local value, recomputed on each recursive `handleFileChanged` call. `VitestWatcher` gets no new fields. The existing user overrides, `watchTriggerPatterns` (`watcher.ts:63-82`) and `forceRerunTriggers` (`watcher.ts:174`), still run before the graph walk, so users can still force reruns.
- **The change does one thing.** It is one commit with a 15-line production edit in one file, plus e2e cases, and no refactoring mixed in. `git log` on `watcher.ts` shows only two earlier commits in recent history, so there is no sign of repeated fixes to this file.

I tested the trade-off the description admits to (a new Tailwind class in `button.ts` no longer reruns `card.test.ts`) against the "fix the fault, not the symptom" principle and its exceptions. It doesn't count as a finding because:
- the watcher's rerun policy is the right place for this rule;
- the rule depends on file type rather than on the case that was reported;
- the description states the trade-off openly instead of hiding it.