## 🟡 Ship with care.

This can merge as it is, but one behavior the fix also changes has no test yet, and the test is worth adding in this PR.

---

### 🟡 1 · The not-found `errorHandler` now applies after `callNotFound`, but no test covers it

The change is in `lib/four-oh-four.js`. Before, the route kept a copy of the not-found context taken before `setNotFoundHandler`'s preReady filled it in. Now the route's 404 context reads through to the live one, so everything that preReady sets reaches it, not just `preHandler`. That includes `errorHandler`. I ran one input against both versions: a route registered first calls `reply.callNotFound()`, and the not-found handler is set with `{ errorHandler }` and then throws. The base commit answers `500 {"message":"boom",...}`. This PR answers `418` from the not-found `errorHandler`. The new test only pins `preHandler`.

| Case | Input | Expected |
|---|---|---|
| The not-found `errorHandler` runs when the route is registered first | `fastify.get('/', (req, reply) => reply.callNotFound())`, then `setNotFoundHandler({ errorHandler }, async () => { throw new Error() })` | The response comes from the not-found `errorHandler`, not the default 500 |

> 🔧 **Fix:** add a route-first `callNotFound` test that fails with the change reverted and shows the not-found `errorHandler` handling the error, alongside the new `preHandler` case.

---

I also confirmed the following:
- The new test `preHandler hook in setNotFoundHandler should be called when callNotFound and the route is registered first` fails with `lib/four-oh-four.js` reverted to the base commit and passes at HEAD.
- The route's own `onSend` is still set on the route-specific context, and the shared not-found context is never written to.
- The context `notFound()` checks for `null` to detect a nested 404 still comes from the not-found `Context`, which sets it to `null`.
