## 🟡 Ship with care.

Nothing here blocks the merge. Finding #1 lets `initialConfig` say compile is on when nothing was compiled, and #2 means no test proves the compiled lookup is actually used. Both should ideally be closed in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | `compile: 1` or `"true"` passes validation and `initialConfig` reports `true`, but nothing is compiled | `fastify.js:386` |
| 2 | 🟡 DESIGN | No test goes red if the compiled lookup stops being used | `lib/route.js`, `fastify.js` |

---

### 🟡 1 · `compile: 1` or `"true"` passes validation and `initialConfig` reports `true`, but nothing is compiled

`fastify.js:386` · A user who sets the option from an env string or as `1` keeps the tree walk, while `fastify.initialConfig` tells them the router is compiled.

The validator runs with `coerceTypes: true` (`build/build-validation.js:139`). It also runs on a deep clone, at `lib/initial-config-validation.js:8`:

```js
function validateInitialConfig (options) {
  const opts = deepClone(options)   // ← coercion lands only in this clone, which becomes initialConfig
```

The new preReady branch at `fastify.js:386` reads the raw, uncoerced option and compares it strictly:

```js
    if (options.routerOptions.compile === true) {   // ← 1 / "true" fail this; the validator accepted them as true
      router.compileRoutes()
      fourOhFour.router.compile()
    }
```

All three search passes ran this against the head tree, with `FindMyWay.prototype.compile` wrapped in a call counter. They printed `true → initialConfig.compile=true, compile() calls=2`, `1 → initialConfig.compile=true, compile() calls=0` and `"true" → initialConfig.compile=true, compile() calls=0`, while `"1"` is rejected as "must be boolean". The other boolean router options don't diverge like this, because find-my-way reads them by truthiness. For a value whose meaning depends on validation, this file already reads back the validated copy, at `fastify.js:926`:

```js
  options.exposeHeadRoutes = initialConfig.exposeHeadRoutes
```

> 🔧 **Fix:** the preReady decision must use the same validated value that `initialConfig.routerOptions.compile` reports. `compile: true` must keep compiling both routers, and `false` or an omitted option must compile neither.

---

### 🟡 2 · No test goes red if the compiled lookup stops being used

The changes to `lib/route.js` and `fastify.js` have no test covering the cases below. The PR says the `routing` arrow is load-bearing ("Otherwise the compiled lookup would never be used"). In a throwaway worktree at head, that line was reverted to `router.lookup.bind(router)` and `test/router-compile.test.js` passed 10/10. Probes showed the reverted build calling `lookup` instead of `_lookupCompiled`. Deleting `fourOhFour.router.compile()` breaks only the `callCount === 2` assertion, which would still pass if the main router were compiled twice.

| Case | Input | Expected |
|---|---|---|
| main router dispatches through the compiled lookup | `compile: true`, after `ready()`, `inject('/users/42')` | find-my-way's compiled lookup path handles the request, not `Router.prototype.lookup` (the test fails with `routing` bound eagerly) |
| 404 router is the one compiled | `compile: true`, `inject('/missing')` | the 404 router's own lookup is the compiled one, checked on that instance rather than by a global call count |
| coercible non-boolean value | `routerOptions: { compile: 1 }` and `{ compile: 'true' }` | `initialConfig.routerOptions.compile` and whether compilation actually ran agree |

> 🔧 **Fix:** each row needs a test that goes red when the corresponding line is reverted. The existing response-level assertions in `router-compile.test.js` stay as they are.

---

Out of scope, but look at this: with `compile: true`, a route with about 700 or more path parameters makes `ready()` reject with `RangeError: Maximum call stack size exceeded`. find-my-way's compiler recurses once per tree node, and those routes boot fine without compile. That's an upstream limit, and it only bites at absurd depth.
