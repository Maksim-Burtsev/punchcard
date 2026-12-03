## 🟠 Ship after #1, #2.

Two changes need fixing before merge, #1 and #2. In both, the fold applies the parser's key-pooling rule in places where the parser does not apply it, so the emitted schema now gives wrong answers in cases the base version got right. #3 needs an answer from the author and #4 can follow.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Nested strict objects fold into a schema that accepts data the parser rejects | `packages/zod/src/v4/core/to-json-schema.ts:493` |
| 2 | 🔴 BLOCKER | Distributing over a `oneOf` lets two branches match, rejecting data the parser accepts | `packages/zod/src/v4/core/to-json-schema.ts:552` |
| 3 | 🔵 QUESTION | On draft-07 and OpenAPI 3.0, a derived named intersection keeps the unsatisfiable `allOf` | `packages/zod/src/v4/core/to-json-schema.ts:590` |
| 4 | 🟡 DESIGN | Several fold and decline paths have no test | `packages/zod/src/v4/core/to-json-schema.ts` |

---

### 🔴 1 · Nested strict objects fold into a schema that accepts data the parser rejects

`packages/zod/src/v4/core/to-json-schema.ts:493` · Anyone who validates against the emitted schema (an API gateway, an OpenAPI consumer, an LLM structured-output contract) now passes `{x: {a, b}}` through, and Zod then rejects it.

When both members declare the same key, the fold treats the key's schemas as another intersection and folds them again:

```ts
      // Every member constrains this key: the ones that declare it say how, and a `catchall` member constrains it too even though it does not name it. The key has to satisfy all of them, which is the same intersection one level down.
      const parts: JSONSchema._JSONSchema[] = [];
      for (const other of objects) {
        const part = other.properties?.[key] ?? undeclaredConstraint(other);
        if (part === null || part === undefined) continue;
        if (!parts.some((seen) => JSON.stringify(seen) === JSON.stringify(part))) parts.push(part);
      }
      const merged =
        parts.length === 1
          ? parts[0]!
          : (foldObjects(parts) ?? ({ allOf: parts as JSONSchema.BaseSchema[] } as JSONSchema.BaseSchema)); // ← pools closedness one level down
```

The parser does not do this. `handleIntersectionResults` pools unrecognized keys only when the issue has an empty path, which means only at the intersection's own top level (`packages/zod/src/v4/core/schemas.ts:2798`):

```ts
    if (iss.code === "unrecognized_keys" && !iss.path?.length) {
```

I ran `z.object({ x: z.strictObject({ a: z.string() }) }).and(z.object({ x: z.strictObject({ b: z.string() }) }))` against the input `{ x: { a: "1", b: "2" } }` and validated the draft-07 output with ajv 8.20.0:

```text
# main
parser: false ajv: false
# this PR
{"type":"object","properties":{"a":{"type":"string"},"b":{"type":"string"}},"required":["a","b"],"additionalProperties":false}
parser: false ajv: true
```

A second pass hit the same mechanism in two more ways:
- With a strict member on one side and a loose one on the other, `x` loses `additionalProperties` and becomes fully open.
- A `catchall` holding a strict object, folded against a declared strict property, behaves the same way.

The PR's sweep checks only one direction: it asks whether every value the parser produces is accepted by the schema. It never checks that every value the schema accepts is parsed, so it could not catch this.

> 🔧 **Fix:** Pool closedness only at the level where the parser pools it. A shared key's object schemas must still reject each other's keys whenever the parser does. The existing `z.object` deep-merge case (`a key both members declare has to satisfy both`) must keep folding, and a test must pin the nested `strictObject` case in both directions.

---

### 🔴 2 · Distributing over a `oneOf` lets two branches match, rejecting data the parser accepts

`packages/zod/src/v4/core/to-json-schema.ts:552` · With a `z.xor` member, valid data that base accepted is now rejected. This is the same class of bug this PR sets out to fix, introduced in a case that worked before.

The fold copies the other members into every branch of the union and keeps the union's keyword:

```ts
    const rest = allOf.filter((m) => m !== union);
    const branches = (union[keyword] as JSONSchema._JSONSchema[]).map((branch) => foldObjects([...rest, branch]));
    if (branches.some((b) => !b)) return;
    folded = { [keyword]: branches } as JSONSchema.BaseSchema; // ← oneOf exclusivity is not preserved
```

Before the fold, the strict branch rejected the base member's key `a`, so only the loose branch matched and `oneOf` held. After the fold, the strict branch has absorbed `a`, both branches match, and `oneOf` fails. I ran `z.looseObject({ a: z.string() }).and(z.xor([z.strictObject({ t: z.literal(1) }), z.looseObject({})]))` against the input `{ a: "s", t: 1 }`, with ajv 8.20.0 on draft-2020-12:

```text
# main
parser: true ajv: true
# this PR
[{"type":"object","properties":{"a":{"type":"string"},"t":{"type":"number","const":1}},"required":["a","t"]},{"type":"object","properties":{"a":{"type":"string"}},"required":["a"]}]
parser: true ajv: false
```

The second pass also found the opposite failure. With `z.looseObject({a}).and(z.xor([z.strictObject({b}), z.strictObject({c})]))`, the input `{a, b}` is rejected by the parser and by base, but the folded schema accepts it. The parser checks each `xor` branch on its own, and the fold pools the loose member's openness into it. Discriminated unions are safe because the discriminator literal keeps the folded branches disjoint, but `z.xor` also emits `oneOf`.

> 🔧 **Fix:** A distributed `oneOf` must accept exactly the inputs the parser accepts, or the fold must decline. The discriminated-union case in `an intersection distributes over a union` must keep folding.

---

### 🔵 3 · On draft-07 and OpenAPI 3.0, a derived named intersection keeps the unsatisfiable `allOf`

`packages/zod/src/v4/core/to-json-schema.ts:590` · The description says "The output is identical on every target", but here the output differs by target. The "Where it declines" list does not mention this case.

On older targets, `flattenRef` pushes the parent's `$ref` into the derived schema's own `allOf`. That gives the array a `$ref` member, so the fold declines:

```ts
        // older drafts can't combine $ref with other properties
        schema.allOf = schema.allOf ?? [];
        schema.allOf.push(refSchema);
```

Pass 1 ran `P = z.intersection(A, B).meta({ id: "P" })` and then `P.describe("d")` as a property, with input `{a: "x", b: 1}`:
- On draft-07 it emitted `"p":{"allOf":[{…closed a},{…closed b},{"$ref":"#/definitions/P"}],"description":"d"}`. The parser accepted the input and ajv rejected it.
- On draft-2020-12 the same input folds and validates.
- Base fails on both targets, so this is not a regression. It is a gap the description says is closed.

> 🔧 **Fix:** Either fold this path too, so the output really is the same on every target, or add it to the documented declines.

---

### 🟡 4 · Several fold and decline paths have no test

`packages/zod/src/v4/core/to-json-schema.ts` changes, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| a `z.record` member declines (the description names this case) | `z.object({ a: z.number() }).and(z.record(z.string(), z.number()))` | output keeps `allOf` of length 2 |
| a union carrying its own keyword declines | `A.and(z.union([X, Y]).describe("U"))` | output keeps `allOf` of length 2 |
| a union branch that cannot fold declines the whole fold | `A.and(z.union([z.object({ v: z.string() }), z.string()]))` | output keeps `allOf` of length 2 |
| wrappers that inherit the `allOf` array fold too | `A.and(B).optional()` as a property, and `.nullable()` on `openapi-3.0` | the property is the folded object, and `nullable: true` survives |
| a named intersection's definition is folded | `A.and(B).meta({ id: "I" })` used twice | `$defs.I` is a single closed object |

> 🔧 **Fix:** Each row needs a test that fails with the change reverted, and the existing intersection tests must keep passing.

---

Out of scope, but worth a look: the new timing check in `large registry converts in linear time` adds a fixed `+ 100` ms. It catches a hoisted fold only when the plain conversion takes more than about 17 ms, so on a fast CI machine it would not catch the regression it guards against.
