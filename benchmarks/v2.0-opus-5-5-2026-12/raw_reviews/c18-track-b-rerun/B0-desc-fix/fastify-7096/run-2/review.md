## 🟡 Ship with care.

Nothing here blocks the merge. Compiled and uncompiled routing returned the same status and body for every request we tried. The tests just don't show that the faster path actually serves requests, and that's worth fixing in this PR.

### 🟡 1 · No test fails if requests stop going through the compiled lookup

The changes are in `lib/route.js` and `fastify.js`. In find-my-way 9.10.2, `compile()` swaps both `lookup` and `find`. So if you revert the `routing` arrow function back to `router.lookup.bind(router)`, routing still answers correctly through the compiled `find`. It just goes through the slower interpreted `lookup` first. I reverted that line in a throwaway worktree and ran `test/router-compile.test.js`: all 10 tests passed. I also deleted `fourOhFour.router.compile()`. Only the `callCount() === 2` assertion failed. The test called "compiles the 404 router" still passed, because it only checks behaviour, and the uncompiled 404 router behaves the same. None of the tests uses hooks. Yet the compile runs in the `preReady` listener registered in `fastify.js`, before the `lib/route.js` `preReady` listener that fills in each route's hooks.

| Case | Input | Expected |
|---|---|---|
| main router requests use the compiled lookup | `compile: true`, `inject('/users/42')` | the main router serves it with find-my-way's compiled lookup, not the tree-walk lookup; with `compile: false` it does not |
| 404 router is actually compiled | `compile: true`, `inject('/missing')` | the 404 router uses the compiled lookup; the test named "compiles the 404 router" fails if `fourOhFour.router.compile()` is removed |
| hooks filled in after compile still run | `compile: true`, a global `onRequest` that sets `x-hook` and a route-level `preHandler`, then `inject` the route | the `x-hook` header is present and the `preHandler` ran |
| malformed URL in compiled code | `compile: true`, `inject('/users/%E0%A4%A')` | `400` with `code === 'FST_ERR_BAD_URL'` |
| semicolon delimiter and case-insensitive params in compiled code | `compile: true`, `useSemicolonDelimiter: true`, `caseSensitive: false`, `inject('/USERS/AbC;x=1')` | params `{ id: 'AbC' }` and query `{ x: '1' }` |

> 🔧 **Fix:** each row needs a test that fails when the matching production line is reverted. The existing compile-on/compile-off behaviour tests should keep passing.

Out of scope, but worth a look:
- **Coerced config value:** `routerOptions: { compile: 'true' }` or `{ compile: 1 }` passes validation, and `initialConfig` reports `true`. But the `=== true` check reads the raw option, so nothing gets compiled. Fastify already treats other router options this way (the coerced copy goes only to `initialConfig`), so the fix belongs at that level, not in this PR.
- **The recompile comment:** the comment at `fastify.js:384` and the description say only "the changed trees" are recompiled. In fact find-my-way's `on()` and `reset()` throw away every compiled tree. In practice no public Fastify call can reach that path, because adding a route after start throws.
