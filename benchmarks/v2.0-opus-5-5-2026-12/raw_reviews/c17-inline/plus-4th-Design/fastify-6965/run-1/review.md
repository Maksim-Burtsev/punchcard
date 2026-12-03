## 🟡 Ship with care.

The fix is sound and safe to merge. The one finding is a missing regression test for a second behavior this change also fixes, and it can be added in this PR.

---

### 🟡 1 · The change also fixes the not-found `errorHandler` in route-first order, and no test covers it

`lib/four-oh-four.js` and `test/404s.test.js` change. The new prototype link makes every not-found context field visible when the route is registered first, not only `preHandler`. I ran a probe against both trees: with the route registered before `setNotFoundHandler({ errorHandler })`, a throwing not-found handler returned `500 {"message":"boom"}` on base and `418 {"custom":"boom"}` on this PR. The added test pins only the `preHandler` case. The nearest existing errorHandler test, "hooks are applied to not found handlers /3", does not use `callNotFound` and does not register a route first.

| Case | Input | Expected |
|---|---|---|
| The not-found `errorHandler` is used after `callNotFound`, route registered first | `fastify.post('/', (req, reply) => reply.callNotFound())`, then `setNotFoundHandler({ errorHandler }, async () => { throw new Error('boom') })`, then POST `/` | the response comes from the custom `errorHandler`, not the default 500 |

> 🔧 **Fix:** add a test for the `errorHandler` case that goes red with the change reverted, and keep the existing `preHandler` subtests passing.

---

How it was checked:
- I reverted `lib/four-oh-four.js` in a throwaway worktree and ran the `preHandler option for setNotFoundHandler` group. The new route-first subtest failed there, and all 12 subtests in the group pass on head.
- The live link also removes the stale snapshot problem for the other fields read through the 404 context. `onSend` still comes from the route. The `kFourOhFourContext === null` check in `notFound` still resolves through the prototype. Nothing in `lib/` reads the context's own keys by iterating, spreading or calling `hasOwnProperty`.
- Building one object on top of another with `Object.create` is already how this codebase layers settings (`lib/route.js:285`, `lib/plugin-override.js:64`), so the fix doesn't add a new pattern.
- The temporary worktrees were removed and the repository's worktree list and status are clean.
