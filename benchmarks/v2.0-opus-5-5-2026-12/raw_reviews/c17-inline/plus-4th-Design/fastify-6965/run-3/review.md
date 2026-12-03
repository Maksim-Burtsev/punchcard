## 🟡 Ship with care.

Nothing here blocks the merge. The fix is correct for root and prefixed not-found handlers, but only the root case has a test. Add the prefixed case in this PR if you can.

### 🟡 1 · The prefixed (encapsulated) route-first path has no test

`lib/four-oh-four.js` changes behavior for two different ways of registering a not-found handler, and the new test covers only one of them.

With `prefix === '/'`, `_setNotFoundHandler` updates the default 404 context in place with `Object.assign`. The new test covers that path. Inside a prefixed plugin, it creates a new context object and stores it on the plugin instance (`lib/four-oh-four.js:173`). That is a separate path to the same `setContext` line, and no test covers it.

I ran a probe against both trees. A route registered before `setNotFoundHandler` inside `register(..., { prefix: '/p' })` that calls `reply.callNotFound()` skipped the not-found `preHandler` on base (`{"ph":false}`) and runs it on head (`{"ph":true}`). Because this is the path behind a security advisory, the encapsulated case needs its own test so a regression there doesn't go unnoticed.

| Case | Input | Expected |
|---|---|---|
| Route registered before `setNotFoundHandler` inside a prefixed plugin | `register(p => { p.get('/x', (req, reply) => reply.callNotFound()); p.setNotFoundHandler({ preHandler }, handler) }, { prefix: '/p' })`, then `GET /p/x` | The not-found `preHandler` runs before the not-found handler |

> 🔧 **Fix:** add a test for the prefixed route-first case that fails when `setContext` goes back to taking a snapshot. The existing root-level `callNotFound` tests should keep passing.

---

Out of scope, but worth knowing: `reply.callNotFound()` runs only the not-found context's `preHandler`. A `preValidation` passed to `setNotFoundHandler` is bound there but never runs on this path. That was already true before this change.
