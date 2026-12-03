## 🟢 Ship it.

You can merge this as is. The new option is off by default, and with it on, Fastify only changes which matcher find-my-way runs; Fastify's own dispatch, 404 handling and constraint handling stay the same.

What this change does, verified:

- [x] `compile()` runs during `preReady`, at `fastify.js:386`. Routes registered later in other `preReady` listeners stay correct, because find-my-way 9.10.2's `_on()` throws away the compiled trees and `_findCompiled`/`_lookupCompiled` rebuild them on the next lookup.
- [x] The 404 router's `defaultRoute`, which `arrange404` rebinds, is still honored. The generated code calls `router._defaultRoute(...)` on each request (`node_modules/find-my-way/lib/compiler.js:134`), so it never holds a stale copy. The 404 contexts are changed in place, so the compiled code sees those changes too.
- [x] Fastify passes no callback to `lookup` unless async constraints are in use (`buildAsyncConstraintCallback` returns `undefined`), so ordinary requests take the compiled `lookup`. Requests with async constraints fall back to `Router.prototype.lookup`, which then calls the compiled `find` on the instance. A test covers that async case.
- [x] I reverted the `lib/route.js` `routing` closure to `router.lookup.bind(router)` in a throwaway worktree and ran `test/router-compile.test.js`: all 10 tests still passed. They pass because the prototype's `lookup` calls `this.find`, and `compile()` has already replaced it. So the closure buys the direct-handler fast path, not correctness. The PR description says the compiled lookup "would never be used" without it, which overstates it.
- [x] `compile` lives only in `routerOptions`. It has a default, a schema entry, a type and a type test, and the `initialConfig` snapshots are updated. Fastify also passes it to the `FindMyWay` constructor, which ignores it.
