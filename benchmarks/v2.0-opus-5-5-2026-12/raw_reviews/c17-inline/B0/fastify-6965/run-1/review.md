## 🟢 Ship it.

Nothing blocks. The route-specific 404 context now inherits from the live not-found context instead of copying it, so hooks filled in later are no longer lost. The new test fails when the fix is reverted.

What this change does, verified:

- [x] **The test fails without the fix.** I reverted only `lib/four-oh-four.js` in a separate worktree and ran `test/404s.test.js`. With the fix, 83 tests pass and 0 fail. Without it, 81 pass and 2 fail: the new subtest and its parent.
- [x] **It also fixes the 404 `errorHandler`, not just `preHandler`.** A probe registered the route first, then called `setNotFoundHandler({ preHandler, errorHandler })`. Before the change, the 404's `preHandler` did not run, and a throw inside the 404 handler went to the default error handler (`{"statusCode":500,…,"message":"boom"}`). With the change, the `preHandler` runs and the custom handler answers (`{"custom404ErrorHandler":"boom"}`). That matches what you get when the handler is registered first.
- [x] **Nothing breaks because the fields are now inherited.** No code in `lib/` lists the own keys of a route context: there is no `Object.keys`, spread, or `hasOwn` on it. The `reply.js:1040` and `handle-request.js:167` checks on `context[kFourOhFourContext] === null` still get `null`, now read from the parent.
- [x] **The linked context is the one that gets updated.** A root `setNotFoundHandler` updates the existing context in place (`Object.assign(this[kFourOhFourContext], context)`). A prefixed one swaps in its new context during `after`, which runs before `preReady`, where `setContext` reads it. Either way, the parent the route context links to is the one that gets the hooks. The route's own `onSend` is set before `setContext` runs (`route.js:389-406`), so keeping it as the route context's own value still works.
- [x] **This follows the codebase's existing approach.** `route.js:285` already builds per-route `logSerializers` with `Object.create(parent)`, so this is not a new technique.
