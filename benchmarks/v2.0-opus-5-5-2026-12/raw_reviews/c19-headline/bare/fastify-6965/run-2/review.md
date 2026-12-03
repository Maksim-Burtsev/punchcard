I found no correctness problems in this range. The fix works and I didn't see any regressions.

**What changed:** In `lib/four-oh-four.js:85`, `setContext()` used to make a copy of the not-found context. It now creates a new object that inherits from that context (`Object.create(...)`). The route's own `onSend` is still set directly on the new object.

**Why this fixes it:**
- When a route is registered first, its setup step runs before the not-found handler's, so the old copy was made while `preHandler` was still `null`.
- With the root prefix `/`, `setNotFoundHandler` fills in the existing default not-found context instead of replacing it. Because the new object reads through to that live context, hooks added later are now visible.
- For a plugin with a prefix, the route's `setContext` runs only after every plugin has loaded. So it already picks up the plugin's own not-found context, and that context's hooks are filled in afterwards and are visible too.
- The new object also inherits `kFourOhFourContext === null` from the not-found context. That stops `callNotFound` from recursing inside a not-found handler, and `lib/handle-request.js:167` still behaves the same.
- Caches that get written while handling a request (`kRequestCacheValidateFns`, `kReplyCacheSerializeFns`) are created on the new object itself when they start as `null`. So no new state is shared compared with the old copy.

**What I ran (no network, not the full suite):**
- The new test passes, and all 83 tests in `test/404s.test.js` pass.
- I wrote a small script that registers a route calling `callNotFound()` *before* `setNotFoundHandler({ preHandler })`, tried at the root and inside a plugin with a `/p` prefix, and ran it on both versions:
  - **Before the fix:** `{"ph":false}` in both cases (the `preHandler` was skipped). In the prefixed case, the not-found context's `onResponse` hook also didn't run.
  - **After the fix:** `{"ph":true}` in both cases, and the hook runs.

  This shows the problem was real and also hit prefixed plugins. It also shows the fix brings back the not-found context's other hooks (such as `onResponse`) when the route is registered first, not just `preHandler`. That's the behaviour you'd expect, but it's wider than the description says.

**Minor points, not blocking:**
- The new test only covers the root prefix. A case with a prefixed plugin would cover the other way the context gets set up.
- The 7-line comment in `setContext` is fairly long for a one-line change. It could be shortened.
