## 🟡 Ship with care.

Nothing here blocks the merge. The one gap is that no test checks the main router actually goes through the compiled `lookup`, which is the change the PR's speedup depends on. Ideally that test lands in this PR.

### 🟡 1 · No test fails if the compiled `lookup` is never used

`lib/route.js` changes `routing` from `router.lookup.bind(router)` to a closure that reads `router.lookup` on every request. That is the line the description says makes compile mode work, and no test reaches this case:

| Case | Input | Expected |
|---|---|---|
| main router dispatches through the compiled `lookup` | `routerOptions: { compile: true }`, after `ready()`, `GET /users/42` | the compiled lookup that `compile()` puts on the router instance is the one called, not `Router.prototype.lookup` |

I checked this in a throwaway worktree. I changed only that line back to `routing: router.lookup.bind(router)` and ran `test/router-compile.test.js`: all 10 tests passed. The prototype `lookup` still calls the `find` that `compile()` put on the instance, so every route still matches and the response assertions can't tell the two paths apart. If someone later switches `routing` back to an eagerly bound lookup, the generated-lookup path (the 1.3x–2x in the benchmarks) disappears without any test failing.

> 🔧 **Fix:** add a test that fails when `routing` is bound to the prototype `lookup` instead of reading `router.lookup` per request. The existing response-level assertions in `router-compile.test.js` should keep passing.
