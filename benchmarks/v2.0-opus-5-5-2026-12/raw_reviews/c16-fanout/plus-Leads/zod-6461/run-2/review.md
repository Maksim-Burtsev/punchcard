## 🟠 Ship after #1.

Finding #1 must be fixed before merge: the fold now emits schemas that accept data Zod rejects. #2 and #3 can follow in a later change.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | The recursive fold pools nested key sets that the parser does not, so the schema accepts values Zod rejects | `packages/zod/src/v4/core/to-json-schema.ts:500` |
| 2 | 🟡 DESIGN | The fold deletes `allOf` in place, so a second `emit` with different options depends on the first | `packages/zod/src/v4/core/to-json-schema.ts:559` |
| 3 | 🟡 DESIGN | The new decline branches and the non-root `$defs` fold have no test | `packages/zod/src/v4/core/to-json-schema.ts` |

---

### 🔴 1 · The recursive fold pools nested key sets that the parser does not, so the schema accepts values Zod rejects

`packages/zod/src/v4/core/to-json-schema.ts:500` · Anyone who validates with the emitted schema (an API gateway, an LLM structured-output contract) now accepts nested objects that `safeParse` then rejects. Base rejected them too, so this is a new disagreement.

When both members declare the same key and both declarations are objects, `foldObjects` calls itself. That pools the nested key sets and makes the nested object open or closed as a whole:

```ts
      const merged =
        parts.length === 1
          ? parts[0]!
          : (foldObjects(parts) ?? ({ allOf: parts as JSONSchema.BaseSchema[] } as JSONSchema.BaseSchema)); // ← top-level pooling rule applied at every depth
```

The parser pools only at the top of the intersection. `handleIntersectionResults` at `packages/zod/src/v4/core/schemas.ts:2798` merges `unrecognized_keys` only when the issue has no path:

```ts
    if (iss.code === "unrecognized_keys" && !iss.path?.length) {   // ← nested unrecognized keys are not pooled; they fail the parse
```

I ran `z.strictObject({ x: z.strictObject({ p: z.string() }) }).and(z.strictObject({ x: z.strictObject({ q: z.string() }) }))` through both trees and validated the emitted schema with ajv 2020:

```
# main
    {"x":{"p":"a","q":"b"}} zod: false ajv: false
# this PR
    {"x":{"p":"a","q":"b"}} zod: false ajv: true
```

The other finders reproduced the same flip for strict & loose, strict & strip, and strict & catchall nested members, on draft-07, and with `io: "input"`. It also happens when a catchall's object schema meets a sibling's object property. In output mode, `z.object` and `z.strictObject` both emit `additionalProperties: false`, so the folded JSON cannot tell the strip case (where pooling is right) from the strict case (where it is wrong). The test comment "object declarations fold, matching the parser's deep merge" covers only the strip case. The PR's 1456-fixture sweep checks only one direction (every value the parser accepts must pass the schema), so this case never showed up.

> 🔧 **Fix:** Below the top level, the emitted schema never accepts a value the parser rejects, so nested members keep their own closedness the way the parser does. The nested strip-object case in "a key both members declare has to satisfy both" keeps producing a schema that accepts the parser's output.

---

### 🟡 2 · The fold deletes `allOf` in place, so a second `emit` with different options depends on the first

`packages/zod/src/v4/core/to-json-schema.ts:559` · Anyone who reuses a `JSONSchemaGenerator` across emits with different `reused` settings gets output that depends on what was emitted before.

`foldIntersection` rewrites the shared `seen` entries destructively:

```ts
  delete json.allOf;          // ← the intersection's structure is gone from ctx.seen for every later emit
  assignProps(json, folded);
```

`emit` in `packages/zod/src/v4/core/json-schema-generator.ts:120` resets the guards because the passes are supposed to re-run cleanly whenever `cycles` or `reused` change:

```ts
    this.ctx.sharedDefsExtractedFor = undefined;
    this.ctx.sharedEmitDoneFor = undefined;
```

The test input was `A = z.object({ a })`, `root = z.object({ p: A.and(z.object({ b })), q: A })`. On this PR, emitting once and then again with `{ reused: "ref" }` gives `p` as an inlined folded object and `q` as `$ref: "#/$defs/__schema0"`. A fresh generator emitting with `{ reused: "ref" }` gives `p` as `allOf: [{ $ref: "#/$defs/__schema0" }, …]`. On base, the second emit and the fresh emit were identical. The output is still valid, but the same inputs now produce different documents depending on emit history. The next pass someone adds after the fold inherits that.

> 🔧 **Fix:** Folding must not consume the state that later emits read: a repeat `emit` with new options produces the same document as a fresh generator, and a single emit's output stays as it is today.

---

### 🟡 3 · The new decline branches and the non-root `$defs` fold have no test

`packages/zod/src/v4/core/to-json-schema.ts` changes, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| A union member that carries an annotation declines | `A.and(z.union([B, C]).describe("U"))` | `allOf` has length 2 and keeps `description: "U"`. With the `Object.keys(union).length !== 1` guard removed, all 438 tests passed while the output became `anyOf` and dropped `"U"`. |
| One union branch is not an object | `A.and(z.union([B, z.string()]))` | `allOf` has length 2, with no `null` branch in the output |
| An intersection extracted into a non-root `$defs` entry is folded | `z.object({ x: I, y: I })` with `reused: "ref"`, or `I.meta({ id })` | `$defs` entry toMatchObject `{ type: "object", properties: { a: {}, b: {} } }` |
| The fold is moved back outside the linear-time guard | the "large registry converts in linear time" fixture | goes red on every run. With the fold moved out, the relative budget `plain.elapsed * 4 + 100` caught the regression in one of two runs (270.6 ms against a 278 ms budget passed). |

> 🔧 **Fix:** Each row has a test that goes red when that branch is removed or the fold is moved, and the existing intersection-folding tests keep passing.

---

Out of scope, but worth a look:
- On draft-07, a `.describe()`'d child of a `.meta({ id })` intersection still emits `allOf: [closed A, closed B, $ref]`, which matches nothing. Base emits the same shape.
- `other.properties?.[key]` reads `__proto__` through the prototype chain, which adds a spurious `{}` part to that key.
