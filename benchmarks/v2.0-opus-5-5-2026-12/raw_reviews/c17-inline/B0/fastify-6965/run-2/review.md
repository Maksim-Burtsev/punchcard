## 🟡 Ship with care.

The fix is correct and safe to merge. Before merging, it would be good to add tests for the other not-found options that this change also fixes.

### 🟡 1 · The fix also changes the not-found errorHandler and other hooks, but only preHandler is tested

`lib/four-oh-four.js` and `test/404s.test.js` change, and no test covers these cases:

The route-specific 404 context used to be a copy taken early. It is now linked to the live not-found context, which is updated later during `preReady`. That means every field set there now applies when the route is registered first, not just `preHandler`. That includes `errorHandler`, `onResponse`, `preSerialization` and `onError`. I checked this with a probe: the route was registered first, and the not-found handler threw while `setNotFoundHandler` had an `errorHandler`. On the base commit the response was `500 {"message":"boom",...}`. On this branch it was `418 {"custom":"boom"}`. That is a real behavior change, and no test would catch it if it broke again.

| Case | Input | Expected |
|---|---|---|
| Not-found `errorHandler` with the route registered first | `fastify.post('/', (req, reply) => reply.callNotFound())` registered before `setNotFoundHandler({ errorHandler }, handler)`, where `handler` throws | The custom `errorHandler`'s status and body are returned, not the default 500 |
| Instance hooks seen by the not-found handler with the route registered first | The same order, with an `onResponse` or `preSerialization` hook added after the route | The hook runs once for the `callNotFound` response |
| Encapsulated not-found handler with the route registered first | Inside `register(plugin, { prefix: '/v1' })`, a route calling `callNotFound()` declared before the plugin's `setNotFoundHandler({ preHandler })` | The plugin's `preHandler` runs, and the root not-found handler is not used |

> 🔧 **Fix:** Each row needs a test that fails when `setContext` is reverted to the snapshot copy. The route's own `onSend` must keep overriding the not-found `onSend` for the route-specific 404 context.
