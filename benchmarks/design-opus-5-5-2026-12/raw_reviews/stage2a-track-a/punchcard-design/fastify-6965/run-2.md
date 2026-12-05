I've read the diff, the 404 module, and the route and reply code that use it. No structural issues survived the review gate, so the verdict is clean. Writing it up now.

## 🟢 Right shape.

This can go on to the `/punchcard` correctness pass. No design rework is needed.

Architectural facts I checked in the code at `HEAD`:

1. **The fix is at the point where the bug is created.** The not-found context's hooks are set later, during `preReady`, by changing the live object in place (`lib/four-oh-four.js:155-166`). Before this change, each route's `preReady` took a one-time copy of that object at `lib/route.js:406`, via `setContext`. If the route was registered first, the copy was taken before those hooks existed. The diff swaps the copy for a live prototype link (`lib/four-oh-four.js:85`). That fixes the stale copy itself; nothing is patched downstream in `reply.js` `notFound` (`lib/reply.js:1039-1055`).
2. **One authoritative home for the facts.** The live not-found context on the instance is now the only source of hook and error-handler state. The per-route not-found context only stores what it overrides: the route's own `onSend` (`lib/four-oh-four.js:86`). The default handler is also replaced by changing the same object in place (`Object.assign(this[kFourOhFourContext], context)` at `lib/four-oh-four.js:169`), so linking to it stays correct after that replacement.
3. **Follows an existing pattern in the repo.** Fastify already uses a prototype link to layer per-route or per-plugin state on top of a parent: `Object.create(this[kLogSerializers])` at `lib/route.js:285` and `lib/plugin-override.js:64`. Request and Reply are layered the same way with `Object.setPrototypeOf`. No new mechanism, helper, or setting is added.
4. **Later writes stay local to each route.** The lazy validator and serializer caches are created by assignment (`lib/request.js:335`, `lib/reply.js:399`). That assignment creates an own property on the per-route context rather than changing the shared parent. So the link is read-only in practice, as the old copy was.
5. **The change is small and does one thing.** It changes one expression in `lib/four-oh-four.js` and adds one regression test. The second commit only removes a null-guard. No refactor is mixed in, and the last 10 commits touching this file show no earlier fixes stacked on `setContext`.