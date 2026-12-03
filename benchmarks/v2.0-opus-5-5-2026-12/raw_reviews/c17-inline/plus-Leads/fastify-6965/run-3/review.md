## 🟢 Ship it.

Nothing blocks. The fix is a single line, the new test fails without it, and nothing else about the not-found context changes.

What this change does, verified:

- [x] **The new test catches the bug.** With only `lib/four-oh-four.js` reverted to the base commit, the new route-first test in `test/404s.test.js` fails. With the change in place, all 12 tests in the `preHandler option for setNotFoundHandler` group pass.
- [x] **The bug is fixed in a running app.** A `GET` route that calls `reply.callNotFound()` and is registered before `setNotFoundHandler({ preHandler })` skips the `preHandler` on the base commit. On this change it runs, and the root `onResponse` still runs on both.
- [x] **The route's 404 context now always sees the live hooks.** `setContext` at `lib/four-oh-four.js:85` builds it with `Object.create` from the live not-found context, so hooks filled in later during `preReady` (`lib/four-oh-four.js:155-166`) are visible whichever is registered first. The route's own `onSend` is still set directly on it and overrides the inherited one.
- [x] **Nothing breaks by not being a plain copy.** The context is used in three places: `notFound` in `lib/reply.js:1040-1046`, `lib/handle-request.js:167` and `lib/route.js:406`. Each only reads properties, and nothing lists keys, checks own properties or makes a copy. The validation and serializer caches (`lib/request.js:334`, `lib/reply.js:398`) are written onto the route's own object, so each route keeps its own cache as before.
- [x] **Nothing new runs beyond the `preHandler`.** Of the not-found handler's public options, only `preHandler` reaches `callNotFound`; `preValidation` is never run on that path. The automated history check flagged that `fastify.js`, `lib/route.js` and `fastify.d.ts` usually change alongside this file. None of them needs to here, because no API or type changed.
