## 🟡 Ship with care.

Nothing blocks the merge. #1 means a non-boolean `compile` value is reported as on while the router never compiles. #2 is a test gap: the new test file would not notice if compiled routing silently stopped being used. Both are worth fixing in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | `initialConfig` says compile is on while the router is never compiled | `fastify.js:383` |
| 2 | 🟡 DESIGN | The new tests pass whether or not requests use the compiled lookup | `lib/route.js`, `fastify.js` |

---

### 🟡 1 · `initialConfig` says compile is on while the router is never compiled

`fastify.js:383` · An operator who sets `compile: 'true'` or `compile: 1`, for example from an env var, sees `initialConfig.routerOptions.compile === true` but gets the uncompiled tree walk, with no error or warning.

The preReady hook added at `fastify.js:383` decides from the raw user object, using a strict comparison:

```js
  avvio.once('preReady', () => {
    // All the routes are registered at this point. Routes added or removed
    // afterwards make find-my-way compile the changed trees again lazily.
    if (options.routerOptions.compile === true) {   // ← raw, uncoerced value
      router.compileRoutes()
      fourOhFour.router.compile()
    }
```

`initialConfig` is built from a validated clone, and the validator in `build/build-validation.js:137` coerces types, so `'true'` and `1` become `true` there and only there. The codebase already handles this for options Fastify consumes itself: it reads the validated value back, as `fastify.js:925` does for `exposeHeadRoutes`:

```js
  // exposeHeadRoutes have its default set from the validator
  options.exposeHeadRoutes = initialConfig.exposeHeadRoutes
```

The diff takes a different route. It adds a second copy of the default at `lib/route.js:684` and keeps reading the raw object:

```js
  // compile is only accepted in routerOptions, not as a top-level option
  routerOptions.compile ??= defaultInitOptions.routerOptions.compile
```

I ran a script that counts `FindMyWay.prototype.compile` calls after `ready()` against both trees:

```text
# main
"true" initialConfig.compile= undefined compile() calls= 0
1 initialConfig.compile= undefined compile() calls= 0
true initialConfig.compile= undefined compile() calls= 0
# this PR
"true" initialConfig.compile= true compile() calls= 0
1 initialConfig.compile= true compile() calls= 0
true initialConfig.compile= true compile() calls= 2
"false" initialConfig.compile= false compile() calls= 0
```

Only `compile` has this split. find-my-way never reads it, so Fastify is its only consumer. The other router options go to find-my-way, which treats them as truthy or falsy, so `'true'` or `1` still turn them on.

> 🔧 **Fix:** decide whether to compile from the validated value, the one `initialConfig` exposes, so the two can never disagree, and keep a single source for the default. Literal `true` and `false` must keep behaving as they do now, and a test should cover a value that gets coerced.

---

### 🟡 2 · The new tests pass whether or not requests use the compiled lookup

`lib/route.js` and `fastify.js` change, and no test checks that requests actually go through the compiled lookup. A finder reverted `routing` in `lib/route.js` to `router.lookup.bind(router)`, which keeps calling the uncompiled lookup after `compile()`. All 10 tests in `test/router-compile.test.js` still passed. The only thing the file checks about compilation is that `compile()` was called twice; every other test checks response bodies, which are identical with or without compilation.

| Case | Input | Expected |
|---|---|---|
| main-router requests use the compiled lookup | `compile: true`, one `inject` to a matched route after `ready()` | the router instance's swapped `lookup` (or the compiled tree's `lookup`) runs for the request; goes red if `routing` captures a bound `lookup` again |
| 404 requests use the compiled 404 lookup | `compile: true`, `setNotFoundHandler` under a prefix, `inject` to a missing URL | `fourOhFour.router`'s compiled lookup serves the request, not just "compile was called" |

> 🔧 **Fix:** each row needs a test that fails if `routing` goes back to a bound `lookup`, or if the 404 router is not compiled. The existing body-level tests should stay as they are.

---

The three passes compared base and head across 7 router-option configs, 41 URLs and 7 method/header combinations, and the outputs were identical. That covers matching, `frameworkErrors`, scoped 404 hooks, async constraints, `findRoute`/`hasRoute` and a constraint strategy added after `ready()`.

Out of scope, but look at two things:
- The `fastify.js:384` comment and the PR say routes added after ready are recompiled lazily. In Fastify, adding a route after `ready()` throws `AVV_ERR_ROOT_PLG_BOOTED`, so only `addConstraintStrategy` ever reaches that path.
- The new `^9.10.0` floor was checked only against the installed find-my-way 9.10.2.
