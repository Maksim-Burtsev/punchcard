## 🟡 Ship with care.

Nothing blocks the merge. #1 can make `compile` look enabled when it isn't, and #2 means the main speedup has no test protecting it. Both are worth fixing in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | `compile: "true"` passes validation and `initialConfig` reports it as on, but nothing gets compiled | `fastify.js:386` |
| 2 | 🟡 DESIGN | Reverting the compiled-lookup wiring leaves every test green | `lib/route.js`, `fastify.js` |

---

### 🟡 1 · `compile: "true"` passes validation and `initialConfig` reports it as on, but nothing gets compiled

`fastify.js:386` · If a user sets the option from an env string or a number, they get no compilation, and `initialConfig` tells them it is enabled.

The new `preReady` gate in `fastify.js:386` checks the raw user value with a strict comparison:

```js
    if (options.routerOptions.compile === true) {
      router.compileRoutes()
      fourOhFour.router.compile()
    }
```

The schema validator coerces `"true"` and `1` to `true`, but only in the deep-cloned `initialConfig`. The codebase already has a way to read the validated value, a few lines below in `fastify.js:926`:

```js
  options.exposeHeadRoutes = initialConfig.exposeHeadRoutes
```

The diff doesn't use that. Instead it adds a third copy of the default in `lib/route.js:685`, which does not normalise the value:

```js
  routerOptions.compile ??= defaultInitOptions.routerOptions.compile
```

I ran a probe against head that builds an app for each value and checks whether the 404 router was compiled:

```
true initialConfig= true 404compiled= true
"true" initialConfig= true 404compiled= false
1 initialConfig= true 404compiled= false
"false" initialConfig= false 404compiled= false
```

A separate probe counted `FindMyWay.prototype.compile` calls: 2 for `true`, 0 for `1` and for `"true"`. Nothing errors or warns.

> 🔧 **Fix:** Whether compilation runs must be decided by the same validated value that `initialConfig.routerOptions.compile` reports. Values that can't be coerced, like `'yes'`, must still be rejected at construction.

---

### 🟡 2 · Reverting the compiled-lookup wiring leaves every test green

These cases in `lib/route.js` and `fastify.js` have no test that fails when they are reverted. Rows 1 and 2 were checked by reverting the change in a throwaway worktree and running `test/router-compile.test.js`:

| Case | Input | Expected |
|---|---|---|
| `routing` uses the swapped-in `router.lookup` | `routing` reverted to `router.lookup.bind(router)`: still 10/10 pass. The bound prototype lookup still calls the compiled `find`, so only the faster leaf-dispatch path is lost, and nothing notices. | With `compile: true` and no async constraints, a request goes through the compiled `lookup`: the router instance's `lookup` is not the prototype's. |
| The 404 router itself is compiled | `fourOhFour.router.compile()` deleted: only the total call count test fails (`1 !== 2`). The test named "compiles the 404 router" still passes. | After `ready()`, `fastify[kFourOhFour].router` is in compiled mode, checked on that router alone and not through a combined call count. |
| A value the validator coerces turns compilation on | `routerOptions: { compile: 'true' }` or `{ compile: 1 }` | Compilation happens, and `initialConfig.routerOptions.compile === true` |
| `compile` at the top level is ignored | `Fastify({ compile: true })` | No compile call, and `initialConfig.routerOptions.compile === false` |

> 🔧 **Fix:** Each row needs a test that fails with its line reverted. The existing equivalence tests for `compile: true` must keep passing.

---

Checked and found clean:
- One finder compared base without compile against head with compile across about 60 URLs × 4 methods × 3 header sets and 9 router-option configs. Another fuzzed 200k random URLs per config directly against find-my-way. Both found zero differences.
- The `arrange404` rebinding of `defaultRoute` is read on every request, as the description says.

Two things to think about, neither a defect:
- The new comment at `fastify.js:384` says routes added or removed later get recompiled lazily. Fastify rejects routes added after boot (`AVV_ERR_ROOT_PLG_BOOTED`), so that path can't happen.
- Compiling the 404 router compiles a tree for every HTTP method, because not-found handlers are registered with `all`. With 5,000 route pairs and 500 prefixed 404 handlers, `ready()` went from 324ms to 1378ms and the heap grew by 158MB.

The scratch worktrees have been removed. Nothing was posted.
