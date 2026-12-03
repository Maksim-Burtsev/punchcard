I found no bugs in `e4ffc205..HEAD`.

**What the change does:** `setContext` in `lib/four-oh-four.js:85` used to make a one-time copy of the not-found context. It now creates an object that inherits from the live not-found context, with the route's own `onSend` kept on top. When a route is registered before `setNotFoundHandler`, the route's setup step runs first. The old code copied the context then, while its `preHandler` was still `null`, so the `preHandler` was later skipped. With the new code, anything filled in later is visible.

**Checks:**
- **The new test catches the bug.** With the old `four-oh-four.js` put back temporarily, the new test failed. With the new code, the `preHandler option for setNotFoundHandler` group passes 12 of 12. `test/404s.test.js` and `test/hooks.test.js` also pass in full (178 passed, 0 failed). The working tree is clean afterwards.
- **Code that reads the 404 context still behaves the same:**
  - `reply.js` `notFound` checks `[kFourOhFourContext] === null`, and `handle-request.js:167` reads the same field. The new object inherits `null` there, as the copy had it.
  - `request.is404` reads `config` through the inherited object and works unchanged.
  - The validation and serialization caches are created on first write, so each route-specific context gets its own unless the parent already has one. Sharing a cache keyed by the same schemas is harmless. Nothing in `lib/` loops over a context's keys or checks own properties.
- **Plugins with their own not-found handler:** the route's setup runs after the plugin installs its not-found context, so `instance[kFourOhFourContext]` already points at the right object. The only problem was the missing hooks, and that is now fixed.
- **Side effect:** `errorHandler` and the other lifecycle hooks are now live too. Before, a route registered first also got a stale `errorHandler` instead of `opts.errorHandler`. The fix improves this as well.
- **Second commit:** dropping `?? null` is safe. The root instance always installs a default not-found context, and `Object.create(null)` gives the same result as the old `Object.assign({}, null)` would have.

One minor point, not a defect: the live not-found context is now used as a prototype. In V8 that can make property lookups slightly slower on 404 requests, which shouldn't matter here.
