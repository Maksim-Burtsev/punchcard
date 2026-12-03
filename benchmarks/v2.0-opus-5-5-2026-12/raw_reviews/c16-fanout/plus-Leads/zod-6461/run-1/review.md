## 🟠 Ship after #1.

Fix #1 before merge. The fold applies the parser's key-pooling rule one level deeper than the parser does, so the emitted schema now accepts values the parser rejects. #2 and #3 are narrower and can land in this PR or a follow-up, and #4 lists the tests to add.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Nested properties are folded as if the parser pooled their keys, and it doesn't | `packages/zod/src/v4/core/to-json-schema.ts:500` |
| 2 | 🟡 DESIGN | Distributing over a `oneOf` drops each branch's own closedness | `packages/zod/src/v4/core/to-json-schema.ts:553` |
| 3 | 🟡 DESIGN | On draft-07, draft-04 and OpenAPI 3.0, a described named intersection is still unsatisfiable | `packages/zod/src/v4/core/to-json-schema.ts:590` |
| 4 | 🟡 DESIGN | Several fold branches have no test | `packages/zod/src/v4/core/to-json-schema.ts` |

---

### 🔴 1 · Nested properties are folded as if the parser pooled their keys, and it doesn't

`packages/zod/src/v4/core/to-json-schema.ts:500` · Anyone validating with the emitted schema now accepts nested objects that the Zod parser on the other side rejects. Before this change, the schema and the parser agreed on these.

When both members declare the same key, the merge recurses into `foldObjects`. That applies "closed only when every member is closed, over the union of keys" to the nested objects too:

```ts
      const merged =
        parts.length === 1
          ? parts[0]!
          : (foldObjects(parts) ?? ({ allOf: parts as JSONSchema.BaseSchema[] } as JSONSchema.BaseSchema));
```

The parser pools keys only for issues at the intersection's own level. `handleIntersectionResults` at `packages/zod/src/v4/core/schemas.ts:2796` collects only `unrecognized_keys` with an empty path. A nested strict object's issue has path `["a"]`, so it is reported as a failure:

```ts
  const collect = (iss: errors.$ZodRawIssue, side: "l" | "r"): boolean => {
    let keys: string[];
    if (iss.code === "unrecognized_keys" && !iss.path?.length) {
```

Run on both trees with ajv 8.20.0: `z.object({ a: z.strictObject({ x: z.string() }) }).and(z.object({ a: z.object({ y: z.string() }) }))`, converted with `{ io: "input" }`, validating `{ a: { x: "1", y: "2" } }`:

```text
# main
#1 parser false, schema false
# this PR
#1 parser false, schema true
```

The same thing happens with output io when both nested members are `strictObject`. The PR reports "0 regressed", but its sweep only checks that values the parser accepts are also accepted by the schema. It never checks the other direction, which is how this got through.

> 🔧 **Fix:** a property's members are pooled only where the parser pools them (the intersection's own level); below that, nested closed members keep their separate `allOf` semantics. The top-level folds the PR fixes must keep working.

---

### 🟡 2 · Distributing over a `oneOf` drops each branch's own closedness

`packages/zod/src/v4/core/to-json-schema.ts:553` · A `z.xor` intersected with a base object can now reject values the parser accepts, and accept values it rejects.

Each union branch is folded together with the rest of the intersection. The pooling rule then reopens a strict branch whenever the base object is loose:

```ts
    const branches = (union[keyword] as JSONSchema._JSONSchema[]).map((branch) => foldObjects([...rest, branch]));
    if (branches.some((b) => !b)) return;
    folded = { [keyword]: branches } as JSONSchema.BaseSchema;
```

Take `z.looseObject({ a: z.string() }).and(z.xor([z.looseObject({ k: z.literal("x") }), z.strictObject({ k: z.literal("x"), a: z.string() })]))` and validate `{ a: "1", k: "x", b: 1 }`. Only the loose branch matches in the parser. After the fold, the two `oneOf` branches are identical, so both match and `oneOf` fails:

```text
# main
#2 parser true, schema true
# this PR
#2 parser false… 
```

Correction to the line above: the actual output is:

```text
# main
#2 parser true, schema true
# this PR
#2 parser true, schema false
```

A finder also ran the reverse case. For `z.looseObject({ a }).and(z.xor([z.strictObject({ x }), z.strictObject({ y })]))`, the parser rejects `{ a: "1", x: "s" }`; base rejected it and this PR accepts it. The same shape with `z.union` is a real fix: the parser accepts there.

> 🔧 **Fix:** distribution over `oneOf` must keep each branch exactly as closed as the parser treats it, or decline. The `anyOf` and discriminated-union folds the PR adds must keep working.

---

### 🟡 3 · On draft-07, draft-04 and OpenAPI 3.0, a described named intersection is still unsatisfiable

`packages/zod/src/v4/core/to-json-schema.ts:590` · Users on the older targets still get a schema that matches nothing for a common shape, although the PR says "the output is identical on every target".

On older targets, `flattenRef` represents the reference to an extracted parent by appending a `$ref` to the child's `allOf`:

```ts
      if (refSchema.$ref && (ctx.target === "draft-07" || ctx.target === "draft-04" || ctx.target === "openapi-3.0")) {
        // older drafts can't combine $ref with other properties
        schema.allOf = schema.allOf ?? [];
        schema.allOf.push(refSchema);
```

The fold then sees a `$ref` member and declines. It is reading a draft-specific encoding as if it were a referenced member. For `I = z.object({ a }).and(z.object({ b })).meta({ id: "I" })` used as `z.object({ y: I.describe("d") })`, the `definitions.I` entry is folded. The `y` site, however, stays `allOf: [closed A, closed B, { $ref }]` on draft-07, so `{ y: { a: "1", b: "2" } }` fails ajv on draft-07 and passes on draft-2020-12.

> 🔧 **Fix:** a `$ref` that `flattenRef` adds for a target encoding must not stop the fold. Either the intersection's own members fold before the ref is appended, or the claim of identical output on every target is narrowed.

---

### 🟡 4 · Several fold branches have no test

`packages/zod/src/v4/core/to-json-schema.ts` and `json-schema-processors.ts` change, and no test reaches these cases. The first three were confirmed by reverting each piece in a throwaway worktree: the intersection tests stayed at 78 passed.

| Case | Input | Expected |
|---|---|---|
| inner intersections fold first | `z.object({ k: A.and(B) }).and(z.object({ k: z.object({ c }) }))` | `k` is one object with `a`, `b` and `c` |
| a union carrying an annotation declines | `z.object({ n }).and(z.union([A, B]).describe("U"))` | the `allOf` is kept and `description: "U"` survives |
| `required` is deduplicated | `z.object({ k: z.string() }).and(z.object({ k: z.string() }))` | `required` is `["k"]` |
| mixed modes in input io | `z.object({ a }).and(z.strictObject({ b }))` with `io: "input"` | folded, with no `additionalProperties: false` |
| a plain record declines, as the description promises | `z.object({ a: z.number() }).and(z.record(z.string(), z.number()))` | the `allOf` is kept |
| an intersection extracted below the root | `z.object({ p: A.and(B).meta({ id: "AB" }) })` | `$defs.AB` is folded and `p` is a `$ref` |
| the linear-time guard | the fold loop moved out of the registry guard | fails with a margin that doesn't depend on machine speed; with the fold hoisted it failed here by only about 50 ms (`270.5 < 220.0`) |

> 🔧 **Fix:** each row has a test that goes red when that piece of the change is reverted.

Out of scope, but look at `packages/zod/src/v4/core/to-json-schema.ts:496`: `other.properties?.[key]` reads the inherited `Object.prototype` for a `__proto__` key. That key then gets `allOf: [{ type: "string" }, {}]`, and a catchall member's constraint on it is skipped.
