## 🟡 Ship with care.

Neither finding blocks the merge, but both are worth fixing in this PR. #1 makes the new flag silently ignore values that validation accepts, and #2 leaves the main change, routing through the compiled lookup, without a test that would catch a revert.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | `compile: 'true'` passes validation and `initialConfig` reports `true`, yet nothing is ever compiled | `fastify.js:386` |
| 2 | 🟡 DESIGN | No test shows that requests actually go through the compiled matcher | `lib/route.js`, `fastify.js` |

---

### 🟡 1 · `compile: 'true'` passes validation and `initialConfig` reports `true`, yet nothing is ever compiled

`fastify.js:386` · A user whose config comes from an env var or a JSON file and sets `compile: 'true'` or `compile: 1` sees `initialConfig.routerOptions.compile === true` but never gets the compiled router, and nothing warns them.

The gate in the `preReady` listener reads the raw options object with a strict check:

```js
    if (options.routerOptions.compile === true) {
      router.compileRoutes()
      fourOhFour.router.compile()
```

The validator runs with `coerceTypes: true`, but it runs on a deep clone, and that clone becomes `initialConfig`. `options.routerOptions` is never coerced. Fastify already handles this for its other validator-defaulted options by reading the value back from the validated copy, at `fastify.js:923`:

```js
  const initialConfig = getSecuredInitialConfig(options)

  // exposeHeadRoutes have its default set from the validator
  options.exposeHeadRoutes = initialConfig.exposeHeadRoutes
```

The diff takes a different route. It fills the default in by hand at `lib/route.js:684`, so the default `false` now lives in both the schema and this line, and the stated value still never gets coerced:

```js
  // compile is only accepted in routerOptions, not as a top-level option
  routerOptions.compile ??= defaultInitOptions.routerOptions.compile
```

I ran this against the head tree with a counter wrapped around `FindMyWay.prototype.compile`:

```
"true" compile() calls= 0 initialConfig= true
1 compile() calls= 0 initialConfig= true
true compile() calls= 2 initialConfig= true
```

> 🔧 **Fix:** Fastify decides whether to compile from the same validated value it reports in `initialConfig`, with the default in one place only. Boolean `true`/`false` must keep behaving as they do now, and a top-level `compile` must still be ignored.

---

### 🟡 2 · No test shows that requests actually go through the compiled matcher

`lib/route.js` and `fastify.js` change, and no test reaches these cases. One pass changed `lib/route.js:115` back to `router.lookup.bind(router)` and left the `compile()` calls in place. All 10 tests in `test/router-compile.test.js` still passed. Matching gives the same results either way, so only the `compile` call count can tell the paths apart.

| Case | Input | Expected |
|---|---|---|
| main router takes the compiled path | `compile: true`, `GET /users/42` after `ready()` | the router's compiled lookup is called, not the prototype tree walk |
| 404 router is compiled separately from the main router | `compile: true`, `GET /api/missing` | the 404 router's own `lookup` is the compiled one; today the `callCount === 2` check also passes if the main router is compiled twice |
| coerced flag | `routerOptions: { compile: 'true' }` | compilation happens, matching `initialConfig.routerOptions.compile` |

> 🔧 **Fix:** Each row gets a test that fails when the `routing` closure goes back to a bound `lookup`, or when one router's compile call is dropped. The existing tests that check matching results stay as they are.

Out of scope, but worth a look: raising find-my-way's minimum to `^9.10.0` changes tree-walk results for everyone, compile or not. One example is `/q/#/u` against `/q/:x(^[a-z]+$)-:y`, which matched on 9.6.0 and returns no match on 9.10.2. This is probably an upstream fix, and fresh installs under `^9.6.0` already resolve 9.10.2.
