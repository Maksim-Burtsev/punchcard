## 🟢 Ship it.

Nothing here blocks the merge. The option is opt-in, off by default, and I found no design problem in this change.

What this change does, verified:

- [x] `compile()` runs once, in `preReady`, on both routers (`fastify.js:386`). It replaces `find` and `lookup` on the router instance itself, not on the prototype. Three entry points therefore pick up the compiled matcher: the new unbound `routing` closure at `lib/route.js:115`, the direct call `fourOhFour.router.lookup(req, res)` at `fastify.js:648`, and `findRoute`.
- [x] Compiling the 404 router does not freeze a stale handler. The generated code and `_lookupCompiled` both end in `router._defaultRoute(...)`, which reads `this.defaultRoute` on every request. So the rebind done by `arrange404` still takes effect.
- [x] Async constraints still work. The three-argument `routing(req, res, done)` call reaches `_lookupCompiled`, which hands callback-form lookups to the regular `lookup`, which then calls the compiled `find`. `test/router-compile.test.js` covers this with an async `secret` constraint.
- [x] There is one source for the default. The schema, `initialConfig`, and the `??=` fallback in `buildRouterOptions` all read `defaultInitOptions.routerOptions.compile`, and the regenerated `lib/config-validator.js` matches `build/build-validation.js`. The `find-my-way` version installed in this checkout is 9.10.2, which satisfies the new `^9.10.0`.
- [x] The test that fails if the feature is reverted is "compiles the routes on ready", which expects exactly two `compile()` calls. I also reverted only the `routing` change in a throwaway worktree, going back to `router.lookup.bind(router)`. All 10 tests in `test/router-compile.test.js` still passed. Requests then go through the compiled `find()` and lose only the fast path where `lookup` calls the handler straight from the matched route. That is a speed difference with identical results, so this file can't detect it.
