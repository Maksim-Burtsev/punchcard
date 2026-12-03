## 🟡 Ship with care.

Nothing here blocks the merge. #1 lets the reported config and the actual router behaviour disagree, and #2 leaves the lookup rewiring untested; both are worth fixing in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | `initialConfig` says compile is on while the routers stay uncompiled | `fastify.js:386` |
| 2 | 🟡 DESIGN | The compiled-lookup dispatch and the coerced flag have no test | `lib/route.js`, `fastify.js` |

---

### 🟡 1 · `initialConfig` says compile is on while the routers stay uncompiled

`fastify.js:386` · If a user passes `compile: 'true'` (say, from an env var) or `compile: 1`, `initialConfig` reports `true`, but `compile()` is never called and nothing warns them.

The new `preReady` block decides from the raw options at `fastify.js:386`:

```js
    if (options.routerOptions.compile === true) {
      router.compileRoutes()
      fourOhFour.router.compile()
```

The value the user sees comes from somewhere else. `getSecuredInitialConfig` validates a deep clone with `coerceTypes: true` (`build/build-validation.js:139`), so `'true'` and `1` both become `true` in `initialConfig`. The raw `options.routerOptions` is never coerced. The codebase already handles this for `exposeHeadRoutes` by reading the validated value back, at `fastify.js:925`:

```js
  // exposeHeadRoutes have its default set from the validator
  options.exposeHeadRoutes = initialConfig.exposeHeadRoutes
```

The diff takes a different route. It adds a second default at `lib/route.js:684` and keeps reading the raw value:

```js
  // compile is only accepted in routerOptions, not as a top-level option
  routerOptions.compile ??= defaultInitOptions.routerOptions.compile
```

I ran this against the PR head, wrapping `FindMyWay.prototype.compile`, with `Fastify({ routerOptions: { compile: v } })` and `await app.ready()`:

```
true initialConfig: true compile() calls: 2
"true" initialConfig: true compile() calls: 0
1 initialConfig: true compile() calls: 0
```

> 🔧 **Fix:** whether the routers get compiled must come from the same validated value that `initialConfig` exposes, so every input the validator accepts as `true` actually compiles both routers. `compile: true` must still compile both, and the default must still compile neither.

---

### 🟡 2 · The compiled-lookup dispatch and the coerced flag have no test

`lib/route.js` and `fastify.js` change, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| `routing` dispatches through the swapped `router.lookup` | `compile: true`, a spy on `Router.prototype._lookupCompiled` installed before `Fastify()`, then `inject('/users/42')` | the spy is called. I put `routing` back to `router.lookup.bind(router)` and ran `test/router-compile.test.js`: all 10 tests passed. The bound lookup still reaches the compiled `find`, so only the direct-handler fast path is lost, and no test notices. |
| a coerced flag still compiles | `routerOptions: { compile: 'true' }`, then `ready()` | `compile` is called twice (main router and 404 router), matching `initialConfig.routerOptions.compile === true` |
| a sync custom constraint under compile | a sync strategy added with `addConstraintStrategy`, two `/t` routes (one constrained, one not) | the constrained route matches only its header value. The only custom-constraint test is async, and async falls back to the prototype `lookup`. |

> 🔧 **Fix:** each row needs a test that goes red with the change reverted, and the existing `router-compile` tests must keep passing.
