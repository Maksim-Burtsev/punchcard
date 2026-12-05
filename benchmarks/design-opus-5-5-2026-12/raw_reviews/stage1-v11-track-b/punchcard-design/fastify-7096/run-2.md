## 🟢 Right shape.

Nothing structural blocks this. Hand it to `/punchcard` for the runtime and correctness pass.

I checked these facts in the code at `HEAD`:

- **The router keeps ownership of the feature.** Fastify adds very little: a schema flag, a default, and one trigger in `preReady` (`fastify.js:386-389`). find-my-way does the actual compiling and the lazy recompile after later route changes. Fastify does not add any cache, compiled-state flag or second copy of the route table. The code reads the router's own `lookup` on every request (`lib/route.js:115`) instead of keeping a separate copy that could go stale.
- **The unbound `routing` wrapper hides one thing on purpose.** `compile()` swaps `lookup` on the router instance. The arrow function at `lib/route.js:115` keeps that swap away from the one caller in `fastify.js:819`. That caller needed no change, and it doesn't have to know whether compiling is on.
- **Calling the 404 router directly matches existing code.** `fastify.js:388` calls `fourOhFour.router.compile()` directly. `defaultRoute` already reaches into the same router the same way (`fourOhFour.router.lookup(req, res)` at `fastify.js:648`), so this adds no new access path. The 404 router still gets its own `defaultRoute` binding from `arrange404` (`lib/four-oh-four.js:49`), not one fixed at construction time.
- **The config follows the usual pattern.** `compile` goes into `defaultInitOptions.routerOptions` and the validator schema (`build/build-validation.js`). The regenerated `lib/config-validator.js` changes only by adding `compile` handling. The `??=` default in `buildRouterOptions` (`lib/route.js:684-685`) keeps `compile` out of `routerKeys`, so it can't be set at the top level like the older router options.
- **The speedup is measured, and the option is off by default.** The PR's own numbers show about a 1.5x faster lookup on a mixed route table and +2.7% end to end on a 60-route app. With a single route the difference is within noise. Since the option defaults to `false`, apps that don't turn it on only pay for one extra function call per request.

I couldn't confirm what find-my-way `^9.10.0` itself exports, because `node_modules` isn't installed. So these checks rely on the PR's description of how `compile()` works, not on the library source. Per the review rules, I made no edits, ran no builds or tests, and spawned no subagents.