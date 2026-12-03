## 🟡 Ship with care.

Nothing here blocks the merge. Fix #1, where the `compile` value Fastify validates is not the value it acts on, and #2, the missing tests, in this PR if you can. In both cases the option can silently stop working while everything still reports success.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | `compile: "true"` passes validation and shows up as `true`, but the router is never compiled | `fastify.js:386` |
| 2 | 🟡 DESIGN | No test pins that requests go through the compiled lookup | `lib/route.js`, `fastify.js` |

---

### 🟡 1 · `compile: "true"` passes validation and shows up as `true`, but the router is never compiled

`fastify.js:386` · If an app sets `compile` from an environment variable or a config file (`"true"`, `1`), validation passes and `initialConfig` says the router is compiled, but every request still walks the tree.

The new `preReady` hook decides on the raw option object:

```js
    if (options.routerOptions.compile === true) {
      router.compileRoutes()
      fourOhFour.router.compile()
```

The config validator runs with `coerceTypes: true` (`build/build-validation.js:139`) on a deep clone. So `"true"` and `1` are accepted and become `true` in `initialConfig`, while the live `options.routerOptions.compile` keeps the original string or number. The codebase already handles this for another validator-defaulted option: it reads the validated value back from `initialConfig` (`fastify.js:925`):

```js
  // exposeHeadRoutes have its default set from the validator
  options.exposeHeadRoutes = initialConfig.exposeHeadRoutes
```

I ran HEAD and counted `FindMyWay.prototype.compile` calls after `ready()`:

```
true -> initialConfig.routerOptions.compile = true | routers compiled = 2
"true" -> initialConfig.routerOptions.compile = true | routers compiled = 0
1 -> initialConfig.routerOptions.compile = true | routers compiled = 0
```

> 🔧 **Fix:** Every input the validator accepts as `compile: true` compiles both routers, so what `initialConfig` reports matches what actually runs. `false`, an omitted option and invalid values like `'yes'` keep behaving as they do now.

---

### 🟡 2 · No test pins that requests go through the compiled lookup

`lib/route.js` and `fastify.js` change, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| Requests are served by the compiled `lookup`, not the prototype lookup bound at startup | `routerOptions: { compile: true }`, `ready()`, then `inject('/users/42')` | The instance-level compiled `lookup` handles the request. I restored the old `router.lookup.bind(router)` in a throwaway worktree and ran `test/router-compile.test.js`: all 10 tests passed. |
| Coerced boolean | `routerOptions: { compile: 'true' }` | Both routers are compiled after `ready()` (see #1) |

> 🔧 **Fix:** Each row gets a test that fails when that part of the change is reverted. The existing routing assertions in `test/router-compile.test.js` keep passing.
