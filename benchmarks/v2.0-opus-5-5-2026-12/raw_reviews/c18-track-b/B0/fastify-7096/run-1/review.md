## 🟡 Ship with care.

Nothing here blocks the merge. #1 means a string or numeric `compile` value turns on nothing while `initialConfig` says it is on, so it is worth fixing in this PR. #2 is a missing test.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | A coerced `compile` value is reported as on but never compiles | `fastify.js:386` |
| 2 | 🟡 DESIGN | No test pins that requests go through the compiled lookup | `lib/route.js` |

---

### 🟡 1 · A coerced `compile` value is reported as on but never compiles

`fastify.js:386` · Suppose a user sets `compile: process.env.ROUTER_COMPILE`, which gives `'true'`, or sets `compile: 1`. `initialConfig.routerOptions.compile` then reads `true`, but the router is never compiled.

The diff decides whether to compile by reading the raw option in the `preReady` hook in `fastify.js:386`:

```js
    if (options.routerOptions.compile === true) {
      router.compileRoutes()
      fourOhFour.router.compile()
    }
```

The config validator runs with `coerceTypes: true` (`build/build-validation.js:139`). It works on a deep clone, so `'true'` and `1` pass validation and come out as `true` in `initialConfig`, while `options.routerOptions` keeps the raw value. The diff gives the option its own default in `buildRouterOptions` at `lib/route.js:685`, separate from the validator's:

```js
  routerOptions.compile ??= defaultInitOptions.routerOptions.compile
```

The codebase already has a pattern for this: when it needs the validator's answer, it reads it back from `initialConfig`, as `fastify.js:925` does for `exposeHeadRoutes`:

```js
  // exposeHeadRoutes have its default set from the validator
  options.exposeHeadRoutes = initialConfig.exposeHeadRoutes
```

I ran three values through the PR head and counted calls to find-my-way's `compile()`:

```
true initialConfig.compile = true compile() calls = 2
"true" initialConfig.compile = true compile() calls = 0
1 initialConfig.compile = true compile() calls = 0
```

> 🔧 **Fix:** whether Fastify compiles must follow the validated value that `initialConfig` exposes, so every value the validator accepts as `true` compiles both routers; `compile: true` keeps compiling them, and `compile: 'yes'` keeps being rejected.

---

### 🟡 2 · No test pins that requests go through the compiled lookup

`lib/route.js` changes `routing` from `router.lookup.bind(router)` to a wrapper that reads `router.lookup` on every request. Without that change, `compile()` replacing `lookup` on the instance would have no effect on request handling. I read every assertion in `test/router-compile.test.js`. They check response bodies and how many times `compile()` is called. None of them checks which `lookup` actually handled the request. Any path through find-my-way returns the same bodies, because `find()` is also swapped on the instance.

| Case | Input | Expected |
|---|---|---|
| the main router dispatches through the compiled lookup | `compile: true`, `GET /users/42`, with a spy on the router prototype's `_lookupCompiled` | the spy is called for the request |
| the 404 router dispatches through the compiled lookup | `compile: true`, `GET /api/missing` with an encapsulated not-found handler | the 404 router's compiled lookup is called and the `api` handler answers |

> 🔧 **Fix:** each row has a test that goes red if the bound `routing` comes back; the existing response assertions in the new test file stay as they are.
