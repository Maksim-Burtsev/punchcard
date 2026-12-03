## 🟡 Ship with care.

Nothing here blocks the merge. Finding #1 means `initialConfig` can report that compile mode is on when it isn't, and #2 means the `lib/route.js` change is unprotected. Both are worth fixing in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | `initialConfig` says compile mode is on, but the routers were never compiled | `fastify.js:386` |
| 2 | 🟡 DESIGN | Reverting the routing and 404-router changes leaves the new tests green | `lib/route.js`, `fastify.js` |

---

### 🟡 1 · `initialConfig` says compile mode is on, but the routers were never compiled

`fastify.js:386` · If someone passes `compile: 'true'` or `compile: 1` (common from env-driven config), they get `initialConfig.routerOptions.compile === true` and the tree walk anyway, with no error.

The new preReady guard reads the raw option, not the validated one:

```js
    if (options.routerOptions.compile === true) {
      router.compileRoutes()
      fourOhFour.router.compile()
    }
```

The config validator runs with `coerceTypes: true` on a deep clone. So `'true'` and `1` become `true` only in `initialConfig`, while the live option keeps the raw value. The default added in `buildRouterOptions` at `lib/route.js:684` copies a default the validator already applies. It only fills `null` or `undefined`, so it does nothing for these inputs:

```js
  // compile is only accepted in routerOptions, not as a top-level option
  routerOptions.compile ??= defaultInitOptions.routerOptions.compile
```

The codebase already has a way to read options whose meaning the validator decides: take them from `initialConfig`. See `fastify.js:925`:

```js
  // exposeHeadRoutes have its default set from the validator
  options.exposeHeadRoutes = initialConfig.exposeHeadRoutes
```

On head, I counted calls to `Router.prototype.compile` for each input. The values are the `routerOptions.compile` passed to `Fastify()`:

```
true initialConfig.compile= true compile() calls= 2
"true" initialConfig.compile= true compile() calls= 0
1 initialConfig.compile= true compile() calls= 0
```

The other boolean router options don't diverge like this, because find-my-way reads them as truthy values. `compile` is the only one Fastify checks itself with `=== true`.

> 🔧 **Fix:** decide whether to compile from the validated value, so that `initialConfig.routerOptions.compile` and the actual router mode always agree. Rejecting `'yes'` and defaulting to `false` must keep working.

---

### 🟡 2 · Reverting the routing and 404-router changes leaves the new tests green

The changes are in `lib/route.js` and `fastify.js`. I reverted `routing` to `router.lookup.bind(router)` in a throwaway worktree and ran five tests from the new file: "compiles the routes on ready", "compiles the 404 router", "real http", "supports asynchronous constraints" and "defaults to false". All five passed.

They pass because the bound prototype `lookup` still calls `this.find`, which `compile()` also swaps. Requests still route correctly but skip `_lookupCompiled`. In other words, the PR's main hot-path claim has no test behind it. The test file covers these cases:

| Case | Input | Expected |
|---|---|---|
| Requests go through the compiled lookup on the main router | `compile: true`, a sync `GET /users/42` | the main router's `_lookupCompiled` handles it, not the prototype `lookup` |
| The 404 router itself is compiled | `compile: true`, `GET /missing` | the 404 router's lookup is the compiled one. Today only an aggregate `callCount === 2` on the shared prototype checks this, and it would also pass if one router were compiled twice |
| `compile` set at the top level is ignored | `Fastify({ compile: true })` | `initialConfig.routerOptions.compile === false` and `compile()` is never called |
| A coercible non-boolean value | `routerOptions: { compile: 'true' }` | the router mode matches `initialConfig`, as in #1 |

> 🔧 **Fix:** each row needs a test that fails when its piece of the change is reverted. The existing response-body assertions should keep passing.

---

Out of scope, but worth checking: `package.json` raises find-my-way to `^9.10.0`, and only 9.10.2 was installed here. Confirm that `compile()` with the instance `lookup`/`find` swap shipped in 9.10.0 itself.
