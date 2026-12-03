## 🟡 Ship with care.

Nothing here blocks merge. Fix #1 before the follow-up PR makes `compile` the default, and add the tests in #2 in this PR, because right now no test notices if the compiled lookup stops being used.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | `initialConfig` can report compile mode as on while the router never compiles | `fastify.js:386` |
| 2 | 🟡 DESIGN | No test proves the compiled lookup is actually used | `lib/route.js`, `fastify.js`, `test/router-compile.test.js` |

---

### 🟡 1 · `initialConfig` can report compile mode as on while the router never compiles

`fastify.js:386` · Anyone who sets the option from config or environment values, such as `compile: 'true'` or `compile: 1`, gets the plain tree-walking router with no error, while `initialConfig.routerOptions.compile` says `true`.

The new gate in the `preReady` listener reads the raw value the user passed and checks it with strict `=== true`:

```js
    if (options.routerOptions.compile === true) {
      router.compileRoutes()
      fourOhFour.router.compile()
    }
```

The validator that produces `initialConfig` runs with `coerceTypes: true` (`build/build-validation.js:139`), but on a copy of the options (`lib/initial-config-validation.js:8`):

```js
  const opts = deepClone(options)
```

As a result, the validated and coerced value goes only into `initialConfig`. The live `options.routerOptions` keeps whatever the user passed, and `buildRouterOptions` only fills in a default when the value is missing (`lib/route.js:685`):

```js
  routerOptions.compile ??= defaultInitOptions.routerOptions.compile
```

Two passes ran this independently with a spy on find-my-way's `compile`. With `compile: true`, `initialConfig` reported `true` and `compile()` was called twice. With `'true'` or `1`, `initialConfig` still reported `true`, but `compile()` was called zero times. The existing router options already have this split between the validated copy and the raw value. This option makes it worse because the strict check fails in the quiet direction: the app looks like it is on and runs uncompiled.

> 🔧 **Fix:** the setting that decides whether the routers compile must be the same value `initialConfig` reports, so either a coercible value turns compile on or validation rejects it; `compile: true` and `compile: false` must keep behaving as they do now.

---

### 🟡 2 · No test proves the compiled lookup is actually used

`lib/route.js` and `fastify.js` change, and no test reaches these cases. Compile mode promises the same matching results, so tests that only compare responses pass whether the compiled code runs or not. One pass checked this: it put `routing` back to `router.lookup.bind(router)`, and every test in `test/router-compile.test.js` still passed. The only test that notices the `compile()` calls being removed counts calls to the prototype method, `compile.mock.callCount() === 2`, and does not check what that leaves in place.

| Case | Input | Expected |
|---|---|---|
| The main router uses the compiled lookup | `routerOptions: { compile: true }`, spy on the router's compiled lookup before `ready`, inject `GET /` | the compiled lookup is called; reverting `routing` to the bound `lookup` makes this test fail |
| The 404 router is compiled, not just answering correctly | compile on, inject `GET /missing` | the 404 router's compiled lookup is called; removing `fourOhFour.router.compile()` alone makes this test fail |
| Coerced option value (finding #1) | `routerOptions: { compile: 'true' }` and `{ compile: 1 }` | either validation rejects the value, or `compile()` runs and `initialConfig` agrees |
| Top-level option is ignored | `Fastify({ compile: true })` | `initialConfig.routerOptions.compile === false` and `compile()` is never called, which locks in the intent of the comment at `lib/route.js:684` |

> 🔧 **Fix:** each row has a test that fails when the matching piece of the change is reverted; the existing response-comparison tests stay as they are.

---

Out of scope, but worth fixing: the comment at `fastify.js:384`, and the PR description, say routes added after ready are recompiled lazily. Fastify rejects any route added after start (`throwIfAlreadyStarted` at `lib/route.js:207`), so nothing in Fastify can reach that path.
