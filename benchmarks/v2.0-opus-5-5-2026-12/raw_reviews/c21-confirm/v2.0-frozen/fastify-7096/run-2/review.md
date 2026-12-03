## 🟡 Ship with care.

Nothing here blocks the merge. Fix both findings in this PR if you can. In #1, a coerced value turns on compile mode in `initialConfig` but the router never actually compiles. In #2, the tests can't tell whether the compiled lookup runs at all.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | `compile: 'true'` is reported as on but never compiles | `fastify.js:386` |
| 2 | 🟡 DESIGN | The tests stay green even when the compiled lookup is bypassed | `test/router-compile.test.js` |

---

### 🟡 1 · `compile: 'true'` is reported as on but never compiles

`fastify.js:386` · An app configured with `compile: 'true'` or `1` reports `initialConfig.routerOptions.compile === true`, but it keeps walking the tree on every request. There is no error and no warning.

The validator coerces types, but it runs on a deep clone. Only the frozen `initialConfig` gets the coerced boolean, as `lib/initial-config-validation.js:7` shows:

```js
function validateInitialConfig (options) {
  const opts = deepClone(options)

  if (!validate(opts)) {
```

The diff's default in `buildRouterOptions` at `lib/route.js:684` only fills in `null`/`undefined`. So the raw string or number passes straight through to the live options:

```js
  // compile is only accepted in routerOptions, not as a top-level option
  routerOptions.compile ??= defaultInitOptions.routerOptions.compile
```

The gate in the `preReady` listener at `fastify.js:386` then checks the raw value with strict equality:

```js
    if (options.routerOptions.compile === true) {
      router.compileRoutes()
      fourOhFour.router.compile()
    }
```

I ran the head commit with `FindMyWay.prototype.compile` wrapped to count calls:

```
true initialConfig.compile= true compile() calls= 2
"true" initialConfig.compile= true compile() calls= 0
1 initialConfig.compile= true compile() calls= 0
"false" initialConfig.compile= false compile() calls= 0
```

The codebase already has a pattern for an option whose validated value matters. `exposeHeadRoutes` is read back from `initialConfig` at `fastify.js:925`. The new option instead adds a second default that never sees the coerced value.

> 🔧 **Fix:** The value that decides whether the routers compile must be the validated value that `initialConfig` reports. `compile: true` must still compile both routers, and an unset `compile` must still leave them uncompiled.

---

### 🟡 2 · The tests stay green even when the compiled lookup is bypassed

`lib/route.js` and `fastify.js` change, and the tests can't tell whether the compiled path handles requests. I reverted `lib/route.js:115` to `routing: router.lookup.bind(router)` in a throwaway worktree and ran `test/router-compile.test.js`: 10 passed, 0 failed. Every response assertion holds just as well on the uncompiled path. The only compile check counts calls to `Router.prototype.compile` (`=== 2`), so compiling the main router twice and skipping the 404 router would also pass.

| Case | Input | Expected |
|---|---|---|
| `routing` reaches the compiled lookup | `compile: true`, `ready()`, inject `GET /` | the main router's `lookup` is find-my-way's compiled lookup, and requests go through it |
| each router is compiled, not just two calls | `compile: true`, `ready()` | the main router and `fourOhFour.router` are each in compiled mode |
| a coerced value matches what `initialConfig` reports | `compile: 'true'` and `compile: 1` | if `initialConfig` says `true`, both routers compile (or the value is rejected) |
| options that compiled code handles separately | `compile: true` with host constraints, `useSemicolonDelimiter: true`, `frameworkErrors` on `/p/%zz` | the same responses as with `compile: false` |

> 🔧 **Fix:** Each row has a test that fails if its part of the change is reverted. The existing response tests keep passing in both modes.

Out of scope, but worth knowing:
- The `^9.10.0` floor still allows find-my-way 9.10.0 and 9.10.1, which lack two fixes that 9.10.2 has: rejecting absolute-URL paths that don't start with `/`, and a length limit on regex param input.
- The comment at `fastify.js:384` says routes added after ready get recompiled. Through Fastify's public API, adding a route after `ready()` throws `AVV_ERR_ROOT_PLG_BOOTED`, so that path can't be reached.
