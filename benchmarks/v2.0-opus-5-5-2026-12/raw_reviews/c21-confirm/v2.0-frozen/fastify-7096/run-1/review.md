## 🟡 Ship with care.

Nothing here blocks the merge. Requests are matched the same way with `compile` on or off. Two things are worth closing in this PR: `compile: 'true'` or `compile: 1` reports compiler mode as enabled but never turns it on, and the `routing` change in `lib/route.js` has no test that fails when it is reverted.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | A coerced `compile` value reports compiled mode but never compiles | `fastify.js:386` |
| 2 | 🟡 DESIGN | The compiled-lookup wiring and the 404-router compile have no test that goes red | `lib/route.js`, `fastify.js` |

---

### 🟡 1 · A coerced `compile` value reports compiled mode but never compiles

`fastify.js:386` · Someone who sets `routerOptions: { compile: 'true' }` or `compile: 1`, for example from an env-driven config, gets an app where `initialConfig` says compile is `true` but neither router is ever compiled.

The validator does not check the options in place. It runs on a deep clone, and that clone becomes `initialConfig` (`lib/initial-config-validation.js:7`):

```js
function validateInitialConfig (options) {
  const opts = deepClone(options)

  if (!validate(opts)) {
```

That validator is built with type coercion on (`build/build-validation.js:139`), so `'true'` and `1` pass and become `true`, but only inside the clone:

```js
    coerceTypes: true,
```

The new preReady check reads the raw, uncoerced user value with a strict comparison (`fastify.js:386`):

```js
    if (options.routerOptions.compile === true) {   // ← 'true' and 1 fail here; initialConfig already says true
      router.compileRoutes()
      fourOhFour.router.compile()
    }
```

I ran the head tree with a counter on find-my-way's `compile()`:

```console
$ node compile-coercion.js <head>
true → initialConfig.routerOptions.compile: true | compile() calls: 2
"true" → initialConfig.routerOptions.compile: true | compile() calls: 0
1 → initialConfig.routerOptions.compile: true | compile() calls: 0
```

For a default that was set by the validator, the codebase already reads the validated value: see `options.exposeHeadRoutes = initialConfig.exposeHeadRoutes` at `fastify.js:926`. This check reads the raw value instead.

> 🔧 **Fix:** the decision to compile and `initialConfig.routerOptions.compile` must come from the same validated value. Either every value the validator accepts compiles, or non-boolean values are rejected. `compile: true` must still compile both routers, and leaving it unset must compile neither.

---

### 🟡 2 · The compiled-lookup wiring and the 404-router compile have no test that goes red

`lib/route.js` and `fastify.js` change, and no test reaches these cases. One finder reverted `routing` to `router.lookup.bind(router)` and deleted the `compile ??=` default in a throwaway worktree. It then ran `test/router-compile.test.js` and `test/internals/initial-config.test.js`, and all 23 tests passed. The reason is that `compile()` swaps `find` as well as `lookup`, so even the old bound lookup still matches against compiled trees. The `routing` change only adds the compiled `lookup` fast path, and nothing pins that path. The 404-router compile is pinned only by the total `callCount === 2`, which can't tell which router was compiled.

| Case | Input | Expected |
|---|---|---|
| A sync-constraint request goes through the compiled lookup | `buildApp({ routerOptions: { compile: true } })`, `ready()`, `inject('/users/42')` | find-my-way's compiled lookup (`_lookupCompiled`) runs for the request, not only the compiled `find` |
| The 404 router itself is compiled | an app with root and `/api` not-found handlers, `compile: true`, `ready()` | the 404 router is one of the instances `compile()` was called on, separately from the main router |
| The compiled lookup handles edge paths the same way | `compile: true`, `inject('/foo/toolongparam')` with `maxParamLength: 5`, plus a malformed `%` URL | same status and body as with `compile: false`, with the fast path confirmed to have run |

> 🔧 **Fix:** each row has a test that fails with the corresponding piece reverted, and the existing `router-compile` and `initial-config` tests keep passing.

---

Out of scope, but worth a look: the comment at `fastify.js:384` and the PR description both say that find-my-way recompiles only the trees that changed. find-my-way 9.10.2 drops every compiled tree on any `on`/`off`. Today nothing depends on this, because Fastify adds no routes after preReady. I also couldn't confirm that `compile()` exists in find-my-way 9.10.0 itself rather than only in the installed 9.10.2. That would need network access, which this review didn't use.
