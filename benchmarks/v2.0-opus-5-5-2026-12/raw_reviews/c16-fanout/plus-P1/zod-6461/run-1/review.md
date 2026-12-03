## 🟠 Ship after #1, #2.

Fix #1 and #2 before merge: in both, the new JSON Schema accepts values that the current schema correctly rejects. #3 and #4 can be handled in this PR or a follow-up.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Nested strict objects under a shared key fold open, so the schema accepts what the parser rejects | `packages/zod/src/v4/core/to-json-schema.ts:500` |
| 2 | 🔴 BLOCKER | A union intersection silently drops an `anyOf`/`oneOf` written by an override | `packages/zod/src/v4/core/to-json-schema.ts:540` |
| 3 | 🔵 QUESTION | On draft-07, draft-04 and OpenAPI 3.0, a described intersection that has an id still emits the unsatisfiable `allOf` | `packages/zod/src/v4/core/to-json-schema.ts:589` |
| 4 | 🟡 DESIGN | The fold's decline paths and registry output have no tests | `packages/zod/src/v4/core/to-json-schema.ts` |

---

### 🔴 1 · Nested strict objects under a shared key fold open, so the schema accepts what the parser rejects

`packages/zod/src/v4/core/to-json-schema.ts:500` · Anyone validating with the emitted schema (OpenAPI request validation, LLM structured output) will accept payloads that the Zod parser then rejects. The base output agreed with the parser here.

When both members declare the same key, `foldObjects` recurses into that key's schemas:

```ts
      const merged =
        parts.length === 1
          ? parts[0]!
          : (foldObjects(parts) ?? ({ allOf: parts as JSONSchema.BaseSchema[] } as JSONSchema.BaseSchema)); // ← top-level pooling rule applied one level down
```

The rule being encoded comes from the parser. There, key pooling happens only at the intersection's own level. Nested `unrecognized_keys` issues are ordinary failures. This is the check in `handleIntersectionResults` at `packages/zod/src/v4/core/schemas.ts:2798`:

```ts
    if (iss.code === "unrecognized_keys" && !iss.path?.length) {
```

The converter now has its own copy of that rule and applies it at every depth. The parser applies it only at path length 0. I ran `z.object({ k: z.strictObject({ x: z.number().optional() }) }).and(z.object({ k: z.strictObject({ y: z.number().optional() }) }))` on both trees and validated `{ k: { x: 1 } }` with ajv 8.20.0 (draft 2020-12):

```
# main
zod false ajv false
# this PR
{"type":"object","properties":{"x":{"type":"number"},"y":{"type":"number"}},"additionalProperties":false}   ← emitted `k`
zod false ajv true
```

Another pass found the same divergence when one side is `z.looseObject`. It also found it in `io: "input"` mode with a strip object, where `{ k: { q: 1 } }` is accepted. The only nested test, "a key both members declare has to satisfy both" (`to-json-schema.test.ts:4121`), uses strip objects, and it uses `toMatchObject`, so it never looks at `additionalProperties`.

> 🔧 **Fix:** A nested object under a shared key keeps each member's own closedness, as the parser does; nested strip objects still merge their properties.

---

### 🔴 2 · A union intersection silently drops an `anyOf`/`oneOf` written by an override

`packages/zod/src/v4/core/to-json-schema.ts:540` · If an override adds a constraint to the intersection as `anyOf` or `oneOf`, the fold silently drops it, and the schema then accepts objects the override was meant to reject.

The guard protects only the four object keywords, but the union path writes `anyOf` or `oneOf`. This is `foldIntersection`:

```ts
  for (const key of FOLDABLE_KEYS) if (key in json) return;   // ← checks type/properties/required/additionalProperties only
  ...
    folded = { [keyword]: branches } as JSONSchema.BaseSchema;  // ← keyword is "anyOf" | "oneOf"
  }
  if (!folded) return;

  delete json.allOf;
  assignProps(json, folded);                                     // ← overwrites the override's anyOf
```

I ran this on both trees: `z.object({ a: z.string() }).and(z.union([z.object({ b }), z.object({ c })]))`, with an override that sets `anyOf: [{ required: ["zz"] }]` on the intersection, then validated `{ a: "s", b: "t" }` with ajv:

```
# main
ajv {a,b} false
# this PR
{"anyOf":[{"type":"object","properties":{"a":…,"b":…},…},{…"c"…}]}   ← no trace of "zz"
ajv {a,b} true
```

The PR says "An `override` also wins". The only test for that, "an override that writes object keywords wins over the fold" (`to-json-schema.test.ts:4361`), covers just `additionalProperties`.

> 🔧 **Fix:** The fold never overwrites a keyword already on the intersection, including the union keyword it would write. Overrides that write object keywords still make the fold step aside.

---

### 🔵 3 · On draft-07, draft-04 and OpenAPI 3.0, a described intersection that has an id still emits the unsatisfiable `allOf`

`packages/zod/src/v4/core/to-json-schema.ts:589` · The PR says "The output is identical on every target". For this shape the result depends on the target.

On the older targets, `flattenRef` adds the parent's `$ref` to the child's `allOf`, and that array is the same one the fold uses as its handle:

```ts
      if (refSchema.$ref && (ctx.target === "draft-07" || ctx.target === "draft-04" || ctx.target === "openapi-3.0")) {
        // older drafts can't combine $ref with other properties
        schema.allOf = schema.allOf ?? [];
```

For `I = A.and(B).meta({ id: "I" })` used as `z.object({ p: I.describe("d"), q: I })` with strict `A` and `B`, one pass got this on draft-07: `definitions.I` folds, but `p` stays as `allOf: [A, B, { $ref }]`, and ajv rejects a value that Zod accepts. On draft 2020-12 the same input folds, but `p` ends up with a `$ref` plus a duplicate inline copy of the body. This is not a regression from base. Do you mean to support this shape, or to list it among the declines?

> 🔧 **Fix:** Either the fold behaves the same on every target for a re-described intersection that has an id, or the PR stops claiming target independence and a test pins the decline.

---

### 🟡 4 · The fold's decline paths and registry output have no tests

`packages/zod/src/v4/core/to-json-schema.ts` adds branches that no test reaches:

| Case | Input | Expected |
|---|---|---|
| a union member that carries an annotation | `z.object({a}).and(z.union([X, Y]).describe("U"))` | `allOf` kept, with the described union as a member |
| a union branch that is not an object | `z.object({a}).and(z.union([z.object({v}), z.string()]))` | `allOf` kept unchanged |
| a successful fold in registry mode | the registry test's `Inter` | asserts `required` and `additionalProperties: false`, not only `properties` |
| strict and loose members under `io: "input"` | `strictObject ∩ strictObject` and `looseObject ∩ strictObject` | closed (`false`) and open, respectively |
| the same intersection reused with `reused: "ref"` | one intersection used twice | the `$defs` entry is folded and both uses point at it |

> 🔧 **Fix:** Each row has a test that fails if the fold is changed to fold, or to decline, the wrong way.

---

Out of scope: the linear-time registry test does fail when the fold is moved out of its guard (one pass ran it: 242 ms against a 234 ms limit). But its fixed `+100` ms margin could let a hoisted fold pass on a faster machine.
