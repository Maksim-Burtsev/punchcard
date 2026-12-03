## 🟡 Ship with care.

Nothing blocks the merge. The fix is correct and its test fails when the fix is reverted, but the fix also changes two other cases that no test covers yet. Add tests for those, ideally in this PR.

### 🟡 1 · The fix's other effects have no test

`lib/four-oh-four.js` now links each route's 404 context to the live not-found context, so `reply.callNotFound()` behaves the same whichever is registered first. That is true for the root handler and for handlers inside a plugin, and it applies to every setting on the not-found context, not only `preHandler`. The new test covers only the root handler's `preHandler`. I ran probe scripts against the code before and after the change, and these two cases changed with no test asserting either:

| Case | Input | Expected |
|---|---|---|
| Not-found handler inside a plugin with a prefix, route registered first | `register(f => { f.get('/x', callNotFound); f.setNotFoundHandler({ preHandler }, h) }, { prefix: '/p' })`, then `GET /p/x` | the `preHandler` runs (before this PR it did not) |
| `setNotFoundHandler`'s `errorHandler` option, route registered first | root `get('/x', callNotFound)`, then `setNotFoundHandler({ errorHandler: → 418 }, handler that throws)` | the response is 418 from the custom error handler (before this PR it was a generic 500) |

> 🔧 **Fix:** each row has a test that fails with the change reverted, and the existing tests in `test/404s.test.js` that register the not-found handler first keep passing.
