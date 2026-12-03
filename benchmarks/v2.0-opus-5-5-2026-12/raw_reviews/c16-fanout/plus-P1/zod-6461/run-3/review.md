## 🟠 Ship after #1, #2.

Fix #1 and #2 before merging. In both, the fold applies the parser's key-pooling rule in places the parser doesn't, so the emitted schema now accepts values that `parse` rejects. #3 and #4 can follow, and #5 lists the cases the tests don't cover.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Nested strict objects under a shared key are merged and stop rejecting each other's keys | `packages/zod/src/v4/core/to-json-schema.ts:494` |
| 2 | 🔴 BLOCKER | Distributing over `z.xor` folds the base into each closed branch, which the parser never does | `packages/zod/src/v4/core/to-json-schema.ts:543` |
| 3 | 🟡 DESIGN | An override-written `anyOf`/`oneOf` is silently replaced by the distributed union | `packages/zod/src/v4/core/to-json-schema.ts:540` |
| 4 | 🔵 QUESTION | On draft-07/04 and OpenAPI 3.0, a clone of an extracted intersection still emits the unsatisfiable `allOf` | `packages/zod/src/v4/core/to-json-schema.ts:589` |
| 5 | 🟡 DESIGN | The fold's ordering, decline and guard paths have no test that goes red | `packages/zod/src/v4/core/to-json-schema.ts` |

---

### 🔴 1 · Nested strict objects under a shared key are merged and stop rejecting each other's keys

`packages/zod/src/v4/core/to-json-schema.ts:494` · Anyone validating with the emitted schema now accepts a nested value that `parse` throws on.

When both members declare the same key, `foldObjects` recurses into that key's subschemas:

```ts
      const parts: JSONSchema._JSONSchema[] = [];
      for (const other of objects) {
        const part = other.properties?.[key] ?? undeclaredConstraint(other);
        if (part === null || part === undefined) continue;
        if (!parts.some((seen) => JSON.stringify(seen) === JSON.stringify(part))) parts.push(part);
      }
      const merged =
        parts.length === 1
          ? parts[0]!
          : (foldObjects(parts) ?? ({ allOf: parts as JSONSchema.BaseSchema[] } as JSONSchema.BaseSchema)); // ← pools key sets one level down
```

The parser pools rejected keys only at the root of the intersection. `handleIntersectionResults` at `packages/zod/src/v4/core/schemas.ts:2798` collects only `unrecognized_keys` issues with an empty path:

```ts
    if (iss.code === "unrecognized_keys" && !iss.path?.length) { // ← a nested strict object's issue has path ["x"] and is never pooled
```

I ran `z.object({ x: z.strictObject({ p: z.string() }) }).and(z.object({ x: z.strictObject({ q: z.string() }) }))` on `{ x: { p: "1", q: "1" } }`. The `schema` column is ajv 8.20.0 validating `z.toJSONSchema(...)`:

```text
// main
nested parse: false schema: false
// this PR
nested parse: false schema: true
```

The parser accepts no value at all for this schema, so the old unsatisfiable output was correct here. The PR's sweep only asserts that values the parser accepts are accepted by the emitted schema, so its "0 regressed" count cannot see this direction.

> 🔧 **Fix:** a key that both members declare folds only where the parser pools, at the intersection's root. Under a shared key, closed subobjects keep rejecting each other's keys; the top-level fold and nested non-strict objects keep folding.

---

### 🔴 2 · Distributing over `z.xor` folds the base into each closed branch, which the parser never does

`packages/zod/src/v4/core/to-json-schema.ts:543` · The emitted schema for `strict & xor(strict, strict)` accepts objects that `parse` rejects.

`foldIntersection` distributes over any member carrying `oneOf` or `anyOf`, and folds the rest into every branch:

```ts
  const unions = allOf.filter((m) => UNION_KEYS.some((k) => Array.isArray(m[k])));
```

That folding happens on this line in the same function:

```ts
    const branches = (union[keyword] as JSONSchema._JSONSchema[]).map((branch) => foldObjects([...rest, branch])); // ← assumes every union lets the parser pool the base's keys
```

`z.xor` runs each option on its own, so a strict option's rejection of the base's key `a` never reaches root-level pooling. I ran `z.strictObject({ a: z.string() }).and(z.xor([z.strictObject({ x: z.string() }), z.strictObject({ y: z.string() })]))` on `{ a: "1", x: "1" }`, with the same ajv check:

```text
// main
xor parse: false schema: false
// this PR
xor parse: false schema: true
```

Two finders also confirmed that plain `z.union` and `z.discriminatedUnion` do pool through the union. The fold relies on that behavior from the parser without encoding it, and `oneOf` alone does not tell it which kind of union it is looking at.

> 🔧 **Fix:** distribute only over unions whose parse result pools the base's keys at the root. A union that does not pool, such as `z.xor`, keeps the `allOf`, and the `z.union` and discriminated-union cases keep folding.

---

### 🟡 3 · An override-written `anyOf`/`oneOf` is silently replaced by the distributed union

`packages/zod/src/v4/core/to-json-schema.ts:540` · An `override` that put a union constraint on an intersection loses it without any error.

The guard that is meant to let overrides win checks only the four object keywords:

```ts
  for (const key of FOLDABLE_KEYS) if (key in json) return;
```

The union branch then writes `anyOf` or `oneOf` onto the same object, at the end of `foldIntersection`:

```ts
  delete json.allOf;
  assignProps(json, folded); // ← overwrites an override's anyOf/oneOf
```

I ran `z.object({ a }).and(z.union([z.object({ x }), z.object({ y })]))` with an override setting `anyOf = [{ required: ["q"] }]` on the intersection. On main, the output kept `"anyOf":[{"required":["q"]}]` beside the `allOf`. On this PR, the output's only `anyOf` is the two folded branches, and the `q` requirement is gone. The keys the guard protects and the keys the fold writes are maintained in two separate places, and they already disagree. That contradicts the description's claim that "an `override` also wins".

> 🔧 **Fix:** the fold declines whenever the intersection already carries any keyword the fold would write or whose meaning a merged object would change. The tested `additionalProperties` override keeps winning.

---

### 🔵 4 · On draft-07/04 and OpenAPI 3.0, a clone of an extracted intersection still emits the unsatisfiable `allOf`

`packages/zod/src/v4/core/to-json-schema.ts:589` · The description says the output "is identical on every target", but on older drafts the same schema still validates nothing.

On older targets, `flattenRef` pushes the parent's `$ref` into the clone's own tracked `allOf` array before the fold runs:

```ts
      // merge referenced schema into current
      if (refSchema.$ref && (ctx.target === "draft-07" || ctx.target === "draft-04" || ctx.target === "openapi-3.0")) {
        // older drafts can't combine $ref with other properties
        schema.allOf = schema.allOf ?? [];
        schema.allOf.push(refSchema); // ← a $ref member, so foldObjects declines
```

I ran `I = z.object({ a }).and(z.object({ b })).meta({ id: "I" })` inside `z.object({ v: I.describe("d"), w: I })`. On draft-2020-12, the PR emits `v` folded into one object with `required: ["a","b"]`. On draft-07, the PR emits `v` exactly as main does: `allOf` of the two closed members plus `{"$ref":"#/definitions/I"}`, which no object satisfies. I ran draft-07 only; draft-04 and OpenAPI 3.0 go through the same `flattenRef` branch but were not run. Is this a known limit, or should the fold see the members before the `$ref` is appended?

> 🔧 **Fix:** either the folded shape matches across targets for a clone of an extracted intersection, or the description and a test state the older-draft exception. The 2020-12 output stays as it is.

---

### 🟡 5 · The fold's ordering, decline and guard paths have no test that goes red

`packages/zod/src/v4/core/to-json-schema.ts` and `packages/zod/src/v4/core/json-schema-processors.ts` change, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| intersections fold innermost first | `z.object({ k: o("a").and(o("b")) }).and(z.object({ k: o("c").and(o("d")) }))` | `k` is one object with `a,b,c,d`. With the fold loop reversed, the intersection and linear-time tests ran 81 passed, 0 failed. |
| a union carrying an annotation declines | `o("a").and(z.union([o("b"), o("c")]).describe("U"))` | the `allOf` is kept and `description: "U"` survives. With the `Object.keys(union).length !== 1` check removed, the same run passed. |
| an override writing `type`, `properties` or `required` declines | an override setting `type: "object"` on the intersection | the `allOf` is kept; only `additionalProperties` is tested today |
| the fold on every target | `"the folded shape is identical on every target"` compares the targets only with each other | the test asserts the folded object itself on draft-04 and OpenAPI 3.0, so it can fail if the fold is removed everywhere |
| the fold hoisted out of the registry guard | `"large registry converts in linear time"`, which asserts `folded.elapsed < plain.elapsed * 4 + 100` | With the fold hoisted, it failed in two runs by 258 vs 240 ms and 249 vs 213 ms. The margin depends on the machine, so the guard should not depend on wall-clock time. |

> 🔧 **Fix:** each row has a test that goes red with the corresponding branch reverted, and the existing intersection tests keep passing.
