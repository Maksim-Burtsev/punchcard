## 🟡 Ship with care.

Nothing here blocks the merge. The fix also changes other route-first 404 behaviour that no test covers yet, and those tests should ideally land in this PR.

---

### 🟡 1 · The other effects of linking to the live 404 context have no test

`lib/four-oh-four.js` changes. Before, the route's 404 context was a snapshot taken before the 404 handler's `preReady` ran. Now it reads the live context through its prototype. That means more than `preHandler` changes when the route is registered first: everything the 404 `preReady` fills in now comes through, including `errorHandler` and the 404 scope's `onResponse`, `onError` and `preSerialization` hooks. I ran one probe on both trees. A route calls `reply.callNotFound()` and is registered before `setNotFoundHandler({ errorHandler }, handlerThatThrows)`. On base it returns the default `500`. On this PR it returns the custom handler's `418`. The new test fails with the fix reverted, but it only covers `preHandler`. No test covers these cases:

| Case | Input | Expected |
|---|---|---|
| 404 `errorHandler` with the route registered first | `fastify.get('/', (req, reply) => reply.callNotFound())`, then `setNotFoundHandler({ errorHandler }, () => { throw new Error() })` | the custom `errorHandler` produces the response, not the default 500 |
| 404 scope `onResponse`/`onError` hooks with the route registered first | same route order, with `addHook('onResponse', …)` in the scope that calls `setNotFoundHandler` | the hook runs for the `callNotFound` request, the same as when the 404 handler is declared first |
| prefixed plugin, route registered before its own 404 handler | `register(p => { p.get('/x', …callNotFound…); p.setNotFoundHandler({ preHandler }, h) }, { prefix: '/p' })` | the prefixed 404 `preHandler` runs |

> 🔧 **Fix:** each row has a test that fails with the change reverted, and the existing 404-first-order `preHandler` tests keep passing.

---

What I checked:
- `onSend` still stays an own property, so the route's `onSend` keeps working.
- `kFourOhFourContext` on the derived object still resolves to `null`, so a `callNotFound` inside a 404 handler still hits the guard in `reply.js:1040`.
- The lazily created validation and serialization caches are keyed by schema, so sharing them through the prototype is harmless.
