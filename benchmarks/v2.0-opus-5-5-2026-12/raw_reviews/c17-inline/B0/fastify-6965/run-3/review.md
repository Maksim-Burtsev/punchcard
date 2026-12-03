## 🟡 Ship with care.

This can merge as it is. The fix does more than the PR says: besides `preHandler`, it also restores `setNotFoundHandler`'s `errorHandler` and its other lifecycle hooks when the route is registered first. Only the `preHandler` case has a test, so the rest should get coverage, ideally in this PR.

---

### 🟡 1 · The fix restores the whole not-found context, but only `preHandler` is tested

`lib/four-oh-four.js` changes, and no test reaches these cases:

The change makes the route-specific 404 context read from the live not-found context instead of a copy. So everything the not-found `preReady` callback fills in becomes visible for routes registered first: every lifecycle hook and `context.errorHandler` (`lib/four-oh-four.js:163`). I ran a probe that registers the route first, calls `reply.callNotFound()`, and has the not-found handler throw. On the base commit the `setNotFoundHandler({ errorHandler })` was ignored and the generic 500 body came back. On this PR the custom error handler now runs.

| Case | Input | Expected |
|---|---|---|
| A not-found `errorHandler` with the route registered first | `fastify.post('/', (req, reply) => reply.callNotFound())`, then `setNotFoundHandler({ errorHandler }, handler)`, where the handler throws | the response comes from the custom `errorHandler`, not the default 500 body |
| A not-found handler re-declared at the root after the route | route registered, then `setNotFoundHandler({ preHandler }, …)` at the root, where the existing context is merged in place by `Object.assign` (`lib/four-oh-four.js:169`) | `preHandler` runs on `callNotFound()` |
| A not-found handler in an encapsulated plugin with the route registered first | inside `register(...)`, route first, then `setNotFoundHandler({ preHandler }, …)` | the plugin's `preHandler` runs on `callNotFound()` from that route |

> 🔧 **Fix:** Each row needs a test that fails with `setContext` reverted to the copy, and the existing route-last `preHandler` tests must keep passing.

---

What I checked:
- The new regression test fails against the base commit. I ran the `preHandler option for setNotFoundHandler` group there: 2 failures, the new subtest and its parent. On this PR that group passes, 12 of 12.
- The route still keeps its own `onSend` as a property set on the new context, so it overrides the not-found one exactly as before.
- `kFourOhFourContext` on the new context still resolves to `null` through the parent context. That means the "already inside the 404 handler" guards in `lib/reply.js:1040` and `lib/handle-request.js:167` behave as they did.
- `kRequestCacheValidateFns` and `kReplyCacheSerializeFns` are filled in lazily. They can now be shared with the parent context, but both are keyed by schema and use the same compilers, so the sharing is harmless.

The scratch worktrees used for these runs are removed, and your repository is unchanged.
