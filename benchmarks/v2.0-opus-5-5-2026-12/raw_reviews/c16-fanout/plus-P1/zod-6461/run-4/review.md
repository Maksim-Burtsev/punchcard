## 🟠 Ship after #1.

Fix #1 before merge: the fold now emits schemas that accept values the parser rejects. Close #2 in this PR if you can, but it doesn't block.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | The fold applies the parser's root-level key pooling where the parser does not pool | `packages/zod/src/v4/core/to-json-schema.ts:500` |
| 2 | 🟡 DESIGN | The fold's ordering, decline guard and wrapper paths have no test | `packages/zod/src/v4/core/to-json-schema.ts` |

---

### 🔴 1 · The fold applies the parser's root-level key pooling where the parser does not pool

`packages/zod/src/v4/core/to-json-schema.ts:500` · Anyone who validates against the emitted schema (gateways, structured-output callers) now accepts objects that `.parse()` then rejects. These are new disagreements, and they run the opposite way from the ones this PR fixes.

When both members declare the same key, `foldObjects` folds their two property schemas by calling itself recursively:

```ts
      const merged =
        parts.length === 1
          ? parts[0]!
          : (foldObjects(parts) ?? ({ allOf: parts as JSONSchema.BaseSchema[] } as JSONSchema.BaseSchema));
```

That recursive call reaches the closedness rule copied from the parser, "closed only when every member is closed, over the union of keys":

```ts
  if (objects.every((object) => object.additionalProperties === false)) {
```

The parser applies that rule only to key rejections at the intersection's own level. Its `handleIntersectionResults` at `packages/zod/src/v4/core/schemas.ts:2798` pools `unrecognized_keys` only when the path is empty:

```ts
    if (iss.code === "unrecognized_keys" && !iss.path?.length) {
```

A nested strict object therefore still rejects its sibling's keys at runtime, but the fold merges them into one object that allows both sets. I ran this on base and head with tsx. Both versions of the parser reject the value, and only this PR's schema accepts it:

```ts
const s = z.object({ meta: z.strictObject({ p: z.string() }) }).and(z.object({ meta: z.object({ q: z.string() }) }));
s.safeParse({ meta: { p: "a", q: "b" } }).error?.issues
// main and this PR: [{"code":"unrecognized_keys","keys":["q"],"path":["meta"],"message":"Unrecognized key: \"q\""}]
z.toJSONSchema(s)
// this PR: {"type":"object","properties":{"meta":{"type":"object","properties":{"p":{"type":"string"},"q":{"type":"string"}},"required":["p","q"],"additionalProperties":false}},"required":["meta"],"additionalProperties":false}
```

On main this was an `allOf` of the two closed `meta` shapes, which rejected the value just as the parser does. The union distribution at `to-json-schema.ts:553` has the same flaw. `z.object({ a: z.string() }).and(z.xor([z.strictObject({ x: z.string() }), z.strictObject({ y: z.string() })]))` now emits a `oneOf` whose first branch is a closed `{a, x}`. That schema accepts `{ a: "1", x: "s" }`, but the parser rejects it (`success: false`), because xor wraps its branch errors in `invalid_union` and the intersection never pools them.

The cause is that the fold reads Zod semantics off emitted keywords that no longer carry them: strict and strip objects both emit `additionalProperties: false`. The same cause shows up on draft-04, where a `z.record(z.enum(["k1"]), z.number())` member has no `propertyNames` keyword. It passes the whitelist and gets folded as a catchall, even though the description says records decline. The resulting draft-04 schema is still unsatisfiable, just as it was before.

The PR's sweep only checks that every value the parser produces is accepted by the emitted schema. It can't see a schema that has become more permissive than the parser, which is why these cases didn't show up.

> 🔧 **Fix:** Pool key sets only where the parser pools them: at the intersection's own level, and through `anyOf`/`oneOf` branches only when the parser's union handling actually pools them. A shared key whose members might reject at a nested path should keep its `allOf`. Also add a test asserting the emitted schema rejects `{ meta: { p, q } }` and the xor input above. Two plain `z.object` members under a shared key must still fold, and the existing mode-grid snapshot must not change.

---

### 🟡 2 · The fold's ordering, decline guard and wrapper paths have no test

`packages/zod/src/v4/core/to-json-schema.ts` and `json-schema-processors.ts` change, and no test in the diff reaches these cases:

| Case | Input | Expected |
|---|---|---|
| Inner intersections fold before outer ones (`ctx.intersections` order) | `A.and(B.and(C).optional())`, with A, B and C plain objects | a single flat object with keys `a, b, c`. Reversing the order of `ctx.intersections` must turn this red. |
| A union member with sibling keywords declines | `A.and(z.union([B, C]).describe("u"))` | the `allOf` is kept and `description: "u"` survives on the union member |
| A wrapper sharing the intersection's `allOf` array folds and keeps its own keyword | `A.and(B).default({...})` and `A.and(B).readonly()` | the folded object, still carrying `default` / `readOnly` |
| Chained `.and()` stays one flat `allOf` when the fold declines (the old snapshot that proved this now shows the folded object) | `A.and(B).and(C.describe("c"))` | `allOf` with exactly three members |
| Folding happens on a non-default target (the "identical on every target" test passes even if no target folds) | the two-object intersection with `target: "draft-07"` | no `allOf`; `type: "object"` with both properties |

> 🔧 **Fix:** Each row needs a test that fails with the corresponding branch reverted. The existing intersection-folding tests should keep passing.

---

Out of scope, but worth a look: with draft-07 and an intersection that has an `id` and is also used via `.describe()`, `flattenRef` pushes a `$ref` into the derived copy's own `allOf`. That copy stays unsatisfiable while its `$defs` entry is folded. It was already unsatisfiable before this PR.
