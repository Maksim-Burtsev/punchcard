## 🟠 Ship after #1, #2.

Before merge, fix #1 and #2: in both, the folded schema now accepts objects that the Zod parser rejects, where the old `allOf` got them right. #3 lists missing tests and can follow in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | The fold pools closed keys below the root, where the parser does not | `packages/zod/src/v4/core/to-json-schema.ts:500` |
| 2 | 🔴 BLOCKER | Records fold on draft-04 and OpenAPI 3.0, and the folded object admits keys the record forbids | `packages/zod/src/v4/core/json-schema-processors.ts:489` |
| 3 | 🟡 DESIGN | Three branches of the fold have no test that goes red | `packages/zod/src/v4/core/to-json-schema.ts` |

---

### 🔴 1 · The fold pools closed keys below the root, where the parser does not

`packages/zod/src/v4/core/to-json-schema.ts:500` · Anyone validating against the emitted schema (a gateway, a generated client, a form) now accepts nested payloads that `parse` always rejects.

The parser pools rejected keys only for an `unrecognized_keys` issue with an empty path, in `handleIntersectionResults` at `packages/zod/src/v4/core/schemas.ts:2798`:

```ts
if (iss.code === "unrecognized_keys" && !iss.path?.length) {   // ← root only
```

`foldObjects` applies that root rule again to every key both members declare, at any depth. It does this by recursing on the shared key's parts:

```ts
      const merged =
        parts.length === 1
          ? parts[0]!
          : (foldObjects(parts) ?? ({ allOf: parts as JSONSchema.BaseSchema[] } as JSONSchema.BaseSchema));   // ← pools nested strict objects too
```

A strict object under a shared key reports at path `["a"]`, so the parser never pools it. That intersection accepts nothing, and the old `allOf` said exactly that:

```pycon
# nested = z.object({ a: z.strictObject({ x: z.string() }) }).and(z.object({ a: z.strictObject({ y: z.string() }) }))
# main
>>> z.toJSONSchema(nested).allOf          # two closed members, matches nothing
>>> nested.safeParse({ a: { x: "", y: "" } }).success
false
# this PR
>>> z.toJSONSchema(nested).properties.a
{"type":"object","properties":{"x":{"type":"string"},"y":{"type":"string"}},"required":["x","y"],"additionalProperties":false}
>>> nested.safeParse({ a: { x: "", y: "" } }).success
false
```

The same over-acceptance shows up in two more places:

- **Other nested members.** It happens with a nested catchall, a nested loose object, or a nested strict and strip pair under `io: "input"`.
- **Union branches.** At line 553, `foldObjects([...rest, branch])` pools root keys into each branch of a `z.union` or `z.xor`. In those cases the parser reports `invalid_union`, which it never pools. Example: `{ k: "", d: "" }` against `z.object({k}).and(z.union([z.strictObject({d}), z.strictObject({e: optional})]))` with `io: "input"`.

The PR's 1456-fixture sweep cannot see any of this, because it only checks that values the parser produces are accepted. It never checks that values the parser rejects are rejected. That is how "0 regressed" sits next to these cases.

> 🔧 **Fix:** pool keys only where the parser pools them: at the intersection's own root, and across union branches only when a branch's failure would really be pooled. Everything nested or not poolable keeps its `allOf`. The flat two-object fold and the nested strip-mode fold in output mode keep producing today's merged object.

---

### 🔴 2 · Records fold on draft-04 and OpenAPI 3.0, and the folded object admits keys the record forbids

`packages/zod/src/v4/core/json-schema-processors.ts:489` · The PR says a `z.record()` member declines. On draft-04 and OpenAPI 3.0 it folds, and the result accepts keys that `parse` rejects.

The record's key schema is only emitted on the two newer targets, at `packages/zod/src/v4/core/json-schema-processors.ts:489`:

```ts
    if (ctx.target === "draft-07" || ctx.target === "draft-2020-12") {
      json.propertyNames = process(def.keyType, ctx as any, {   // ← the only thing that makes a record unfoldable
```

The fold has no idea what a record is. It declines only because of `propertyNames`, which is not one of the whitelisted keywords at `packages/zod/src/v4/core/to-json-schema.ts:465`:

```ts
const FOLDABLE_KEYS = new Set(["type", "properties", "required", "additionalProperties"]);
```

On the older targets a record is just `{type, additionalProperties, required}`. It folds, and `undeclaredConstraint` treats the record's value type as a catchall:

```pycon
# rec = z.record(z.enum(["x"]), z.number()).and(z.strictObject({ a: z.string().optional() }))
# main, draft-04
{"allOf":[{"type":"object","additionalProperties":{"type":"number"},"required":["x"]},{"type":"object","properties":{"a":{"type":"string"}},"additionalProperties":false}]}
# this PR, draft-04
{"type":"object","properties":{"a":{"allOf":[{"type":"number"},{"type":"string"}]}},"required":["x"],"additionalProperties":{"type":"number"}}
>>> rec.safeParse({ x: 1, q: 5 }).success
false
```

The old schema rejected `{x: 1, q: 5}`, as the parser does. The folded schema accepts it. This also breaks the PR's claim that "the output is identical on every target": on draft-07 the same intersection keeps its `allOf`.

> 🔧 **Fix:** whether a member may fold should depend on what the member is (an object, not a record), not on which keywords the current target happened to emit. A record member keeps its `allOf` on every target, and object-and-object folds stay as they are.

---

### 🟡 3 · Three branches of the fold have no test that goes red

`packages/zod/src/v4/core/to-json-schema.ts` adds these branches, and no test reaches them:

| Case | Input | Expected |
|---|---|---|
| A union member with a sibling key declines (`Object.keys(union).length !== 1`) | `z.object({a}).and(z.union([...]).describe("pick one"))`, or `.nullable()` on `openapi-3.0` | the `allOf` stays and `description` / `nullable` survive. With the guard removed, both are silently dropped. |
| Every holder of the shared `allOf` array is folded, not just the first | `z.object({ x: I, y: I.optional() })` where `I = A.and(B)` | `x` and `y` both fold. With the fan-out reduced to one holder, `y` keeps `allOf` and the existing tests stay green. |
| The fold kept inside the registry's shared-emit guard | the 2000-schema registry with the fold moved outside the guard | the assertion fails on any machine. Today's bound, `plain * 4 + 100`, catches a roughly 9x slowdown only while the plain run takes more than about 20 ms. Here it failed by about 18%. The plain run is also timed cold, ahead of the warm folded run. |

> 🔧 **Fix:** each row gets a test that goes red with that branch reverted or the fold moved, and the existing intersection tests keep passing.

---

Out of scope, but worth a look: three inputs still emit the old unsatisfiable `allOf`, the same as before this PR:

- On draft-07 and older, an intersection with an `id` that is then wrapped (`.describe()`, `.refine()`) stays an unsatisfiable `allOf`, because `flattenRef` appends a `$ref` into its `allOf`.
- When an inner intersection is wrapped in `.describe()` before being intersected again, the folded inner object carries a `description`, so the outer fold declines.

I didn't run the full test suite, as you asked. The evidence comes from base-vs-head probes and a few single targeted vitest runs in temporary worktrees. Those worktrees have been removed, and your repository was not touched.
