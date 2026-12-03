## 🟡 Ship with care.

Nothing blocks the merge, but the tests don't prove the two new code paths do anything: they stay green with the `routing` change reverted, and the test named after the 404 router stays green with that compile removed.

### 🟡 1 · The tests can't tell whether the compiled lookups are used

`lib/route.js` and `fastify.js` change, and no test reaches these cases. We reverted `routing` to `router.lookup.bind(router)` in a throwaway worktree and ran `test/router-compile.test.js`: 10 of 10 tests still passed. We then deleted only `fourOhFour.router.compile()` and ran it again. The only failure was "compiles the routes on ready", whose check is a count of 2 `compile()` calls on the shared prototype. Calling the main router's `compile()` twice would also pass that check. The test named "compiles the 404 router" stayed green.

| Case | Input | Expected |
|---|---|---|
| The main router dispatches through the compiled lookup | `routerOptions: { compile: true }`, a plain `GET /users/42` | The router's compiled lookup (`_lookupCompiled`) handles the request. The test goes red when `routing` is bound eagerly again. |
| The 404 router instance itself is compiled | `compile: true`, `ready()` | The 404 router is in compiled mode, checked on that instance. A count on the shared prototype is not enough. |
| `caseSensitive: false` keeps the param's original case | `compile: true, caseSensitive: false`, route `/foo/:id`, `GET /FOO/AbC` | `{ id: 'AbC' }`. The existing case uses an already-lowercase param, so a compiled path that lowercased values would still pass. |
| `maxParamLength` on regex params and multi-param segments | `compile: true, maxParamLength: 5`, routes `/:id(^\\d+$)` and `/:a-:b`, values longer than 5 characters | 414 for both. The compiler checks length separately for each of these param kinds. |

> 🔧 **Fix:** Each row needs a test that goes red with its line reverted or removed. The 10 existing tests in `test/router-compile.test.js` must keep passing.

Out of scope, but worth a look:
- `routerOptions` values are coerced only in the validated `initialConfig` copy. The router reads the raw values.
  - This is not new. `ignoreTrailingSlash: 'false'` reports `false`, yet `/a/` returns 200.
  - The new option fails the other way: `compile: 'true'` or `1` shows `initialConfig.routerOptions.compile === true`, but `compile()` is never called.
- find-my-way doesn't cache the result for a method that has no route tree. Under compile, every such request tries to compile that tree again: about 18 ns per lookup instead of 8 ns in a micro-benchmark.
