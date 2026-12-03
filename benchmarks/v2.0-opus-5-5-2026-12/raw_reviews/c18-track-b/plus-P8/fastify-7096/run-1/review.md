## 🟡 Ship with care.

Nothing here blocks the merge. I'd close #1 and #2 in this PR: one is a small config-ownership fix, the other adds tests that check compile mode is actually in effect.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | `compile` is read from the raw options, so `initialConfig` can say compile is on while nothing was compiled | `fastify.js:386` |
| 2 | 🟡 DESIGN | No test proves the compiled matcher is actually used | `lib/route.js`, `fastify.js` |

---

### 🟡 1 · `compile` is read from the raw options, so `initialConfig` can say compile is on while nothing was compiled

`fastify.js:386` · An operator who sets the option from env-style config (`'true'`, `1`) sees `initialConfig.routerOptions.compile === true`, but both routers keep walking the tree on every request.

The preReady hook checks the option the user passed in, untouched:

```js
    if (options.routerOptions.compile === true) {
      router.compileRoutes()
      fourOhFour.router.compile()
    }
```

The validator runs with `coerceTypes`, but on a clone, so `'true'` and `1` become `true` only in `initialConfig`. For options whose value the validator owns, this codebase already copies the validated value back into `options`, at `fastify.js:925`:

```js
  // exposeHeadRoutes have its default set from the validator
  options.exposeHeadRoutes = initialConfig.exposeHeadRoutes
```

This diff doesn't do that. It adds a second copy of the default in `buildRouterOptions` at `lib/route.js:684`, which repeats a default the schema already declares:

```js
  // compile is only accepted in routerOptions, not as a top-level option
  routerOptions.compile ??= defaultInitOptions.routerOptions.compile
```

I ran a probe on head that wraps find-my-way's `compile` with a counter, builds `Fastify({ routerOptions: { compile: v } })` for each value and calls `ready()`. Its output:

```
true initialConfig= true compileCalls= 2
"true" initialConfig= true compileCalls= 0
1 initialConfig= true compileCalls= 0
```

> 🔧 **Fix:** the compile decision and `initialConfig.routerOptions.compile` must come from the same validated value, with the default declared only in the schema. An explicit boolean `true`/`false` must keep behaving as it does now.

---

### 🟡 2 · No test proves the compiled matcher is actually used

`lib/route.js` and `fastify.js` change, but almost every assertion in `test/router-compile.test.js` compares responses, and responses are the same with compile on or off. In a throwaway worktree, putting `routing` back to `router.lookup.bind(router)` left the file at 10 of 10 passing. A probe then counted 0 calls to the compiled `lookup` for a matched route. The only guard on either `compile()` call is the mocked call count of 2 at `test/router-compile.test.js:75`.

| Case | Input | Expected |
|---|---|---|
| main router uses the compiled `lookup` | `compile: true`, `GET` a registered route after `ready()` | the router instance's swapped `lookup` is the one called, not the prototype's |
| 404 router is compiled and uses it | `compile: true`, `GET /missing` with a prefixed `setNotFoundHandler` | the 404 router's own `lookup` handles it, and the prefixed handler responds |
| coerced value | `routerOptions: { compile: 'true' }` | compile mode matches what `initialConfig.routerOptions.compile` reports (see #1) |
| case-insensitive params under compile | `caseSensitive: false`, route `/foo/:id`, `GET /FOO/ABC` | `params.id === 'ABC'` (original case kept) |

> 🔧 **Fix:** each row has a test that fails if that piece of the change is reverted (the arrow back to `bind`, either `compile()` call removed). The existing response-equivalence tests stay as they are.

Out of scope, but look at find-my-way's compiler: it recurses once per tree level. A probe app with 600 nested parametric routes made `ready()` reject with `RangeError: Maximum call stack size exceeded` when `compile: true` was set, and started normally without it. That throw also skips the `onClose` registration that follows it at `fastify.js:391`.
