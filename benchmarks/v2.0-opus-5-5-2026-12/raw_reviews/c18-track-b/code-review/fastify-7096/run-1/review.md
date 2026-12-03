Found 4 issues. The first one I reproduced; the other three I didn't run. There is no CLAUDE.md in the repo, so I had no project conventions to check against.

4 findings (1 🔴 Important, 1 🟣 Pre-existing, 2 🟡 Nit):

1. 🔴 Important `fastify.js:386`: Setting `routerOptions.compile` to `'true'` or `1` passes validation, and `initialConfig.routerOptions.compile` reports `true`, but the routers are never compiled. The validator converts the value to a boolean only on a cloned config, while the preReady hook tests the raw `options.routerOptions.compile === true`. Fix: check `initialConfig.routerOptions.compile` (or turn the value into a boolean in `buildRouterOptions`) so the switch matches what was validated and exposed.

   Failure scenario: Fastify({ routerOptions: { compile: 'true' } }) or compile: 1, then ready(). I ran this: initialConfig.routerOptions.compile === true, but Router.prototype.compile is called 0 times, so the option is silently ignored. With compile: true it is called 2 times.

2. 🟣 Pre-existing `lib/four-oh-four.js:36`: The 404 router is built with only `onBadUrl`, `onMaxParamLength` and `defaultRoute`. It ignores `ignoreTrailingSlash`, `ignoreDuplicateSlashes`, `caseSensitive`, `maxParamLength` and `useSemicolonDelimiter`. This PR now compiles that router and the new docs present it as matching the main router's semantics, but that was never true. Fix: pass the matching-related routerOptions to the 404 FindMyWay instance, or say in the docs that it doesn't get them.

   Failure scenario: routerOptions { caseSensitive: false }, plus setNotFoundHandler under prefix '/api' → GET /API/missing doesn't match the '/api/*' 404 route and goes to the root 404 handler instead.

3. 🟡 Nit `lib/route.js:115`: Every app now goes through an extra arrow-function hop on each request, even with `compile: false` (the default). The old code used `router.lookup.bind(router)`. The wrapper is only needed because `compile()` replaces `router.lookup`. Fix: keep the bound lookup and switch `routing` to the instance's current lookup inside `compileRoutes`. Or install the wrapper only when `routerOptions.compile` is true.

   Failure scenario: Default config, under heavy request load: each request makes one more function call in the routing hot path than before, with no benefit when compile is off.

4. 🟡 Nit `docs/Reference/Server.md:934`: The docs say compile mode makes lookups faster. But if any async constraint strategy is registered, every request falls back to the uncompiled tree walk. `wrapRouting` then passes a callback as the 3rd argument, and find-my-way's `_lookupCompiled` sends that to `Router.prototype.lookup`. Fix: add this limitation to the 'Keep in mind' list.

   Failure scenario: routerOptions: { compile: true, constraints: { secret: <async deriveConstraint> } } → the router is compiled, but no request ever uses the compiled matcher, so there is no speedup. The docs don't mention this.
