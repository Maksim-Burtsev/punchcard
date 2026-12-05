<!-- punchcard design sha=2948d24ab3ffa4228d6eed4275fa27ab35138102 base=ad208cc2911a0b48a6afae8bcae2f67de1393089 -->
## 🟢 Right shape.

Hand to `/punchcard` for executed regression proof.

- ✅ Owning layer: the change to which tests rerun lives in `VitestWatcher.handleFileChanged` (`packages/vitest/src/node/watcher.ts:201-211`, `:236`), where rerun decisions are already made, and not in Vite's module graph or the CSS plugin.
- ✅ House pattern: it uses Vite's `isCSSRequest`, which Vitest already re-exports (`packages/vitest/src/public/node.ts:205`) and which `packages/browser/src/node/index.ts:398` and `packages/coverage-istanbul/src/provider.ts:67` already call. It adds no new CSS matcher.
- ✅ No new type, config option, cache or field: the policy is one local `const` read inside the existing importer walk.
- ✅ Single-hat diff: one behavior change in one source file, plus e2e fixtures in `test/e2e/test/watch/file-watching.test.ts`, with no restructuring mixed in.
