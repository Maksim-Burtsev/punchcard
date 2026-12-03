I found no correctness problems in `e4ffc205..HEAD`. The change does what the description says.

**What changed:** `lib/four-oh-four.js:85` used to make a one-time copy of the not-found handler's settings for each route. It now links each route's copy to the live settings with `Object.create`. Hooks added later in startup are therefore visible, and each route still keeps its own `onSend`.

**What I checked:**
- **The fix is real.** I put the original `lib/four-oh-four.js` back and ran only `test/404s.test.js`: the new test failed (81 passed, 2 failed — the new test and the group that contains it). With the change in place, all 83 tests pass. I then restored the changed file, and `git status` is clean.
- **Calling `callNotFound` from inside the not-found handler still works.** The check at `lib/reply.js:1040` looks for a `null` link to a not-found context. The linked copy picks up that `null` from the original, so this case still sends a plain 404 as before.
- **Cached state behaves the same as before.** The serializer and validator caches at `reply.js:398` and `request.js:335` are written onto the route's own copy. Shared objects such as `_parserOptions` were already shared under the old copy, so nothing new is shared.
- **The settings are never missing when copied.** `fastify.js:439` always installs a default not-found handler before startup finishes. So the null check removed in the second commit (`f67337e2`) only covered a case that can't happen.
- **A side benefit:** with route-first ordering, an `errorHandler` passed to `setNotFoundHandler` is now also picked up, where before it was silently dropped.
- **Lint:** eslint passes on both changed files.

Two existing limitations are untouched by this change. `callNotFound` only runs `preHandler`; it skips `preValidation` and the not-found handler's own `onSend`. The new test only covers the case at the root instance, not inside a plugin with a prefix.
