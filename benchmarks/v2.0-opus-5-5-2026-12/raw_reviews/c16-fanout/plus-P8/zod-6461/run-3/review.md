## 🟠 Ship after #1, #2.

#1 and #2 must be fixed before merge: one makes some intersections emit a document validators refuse to compile, the other makes nested strict objects accept data the parser rejects. #3 and #4 can be settled in this PR or soon after; #5 lists the missing tests.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | A key named `constructor` or `toString` makes the emitted schema invalid | `packages/zod/src/v4/core/to-json-schema.ts:496` |
| 2 | 🔴 BLOCKER | Nested strict objects are pooled, so the schema accepts what the parser rejects | `packages/zod/src/v4/core/to-json-schema.ts:500` |
| 3 | 🟡 DESIGN | An override that wrote `anyOf`/`oneOf` is silently overwritten | `packages/zod/src/v4/core/to-json-schema.ts:540` |
| 4 | 🔵 QUESTION | A record member folds on draft-04 and OpenAPI 3.0 | `packages/zod/src/v4/core/to-json-schema.ts:540` |
| 5 | 🟡 DESIGN | Several fold and decline branches have no test | `packages/zod/src/v4/core/to-json-schema.ts` |

---

### 🔴 1 · A key named `constructor` or `toString` makes the emitted schema invalid

`packages/zod/src/v4/core/to-json-schema.ts:496` · Any intersection where one side declares a key that shares a name with an `Object.prototype` member now produces a document that ajv refuses to compile. Before this change the same schema compiled.

The per-member lookup in `foldObjects` reads `properties` through the prototype chain:

```ts
        const part = other.properties?.[key] ?? undeclaredConstraint(other);  // ← member without `constructor` yields Object
        if (part === null || part === undefined) continue;
```

The guard two lines up uses `hasOwnProperty` for the accumulator only. So for `constructor`, the member that does not declare it contributes the function `Object`, and that serializes to `null`. Same input on both trees:

```pycon
# main
constructor {"allOf":[{…"constructor":{"type":"string"}…},{…"b":{"type":"number"}…}]} | ajv: false | zod: true
# this PR
constructor {"type":"object","properties":{"constructor":{"allOf":[{"type":"string"},null]},"b":{"type":"number"}},…} | ajv: THROW: schema is invalid: data/properties/constructor/allOf/1 must be object,boolean | zod: true
```

That input was `z.object({ constructor: z.string() }).and(z.object({ b: z.number() }))`. The same path makes a `__proto__` key get `Object.prototype` (`{}`) as a part instead of the sibling's catchall constraint, so that key loses the catchall. The existing `__proto__` test checks only own-ness and `required`, not the value.

> 🔧 **Fix:** every lookup into a member's `properties` treats it as an own-key dictionary. A `constructor`, `toString` or `__proto__` key folds to exactly the parts its members declare or their catchall imposes. Ordinary keys keep folding as they do now.

---

### 🔴 2 · Nested strict objects are pooled, so the schema accepts what the parser rejects

`packages/zod/src/v4/core/to-json-schema.ts:500` · A consumer validating against the emitted schema, such as an OpenAPI client or an LLM structured-output producer, now accepts payloads that `z.parse` rejects. The cause is that the fold applies the top-level key-pooling rule at every depth.

When both members declare the same key, `foldObjects` recurses on the parts:

```ts
      const merged =
        parts.length === 1
          ? parts[0]!
          : (foldObjects(parts) ?? ({ allOf: parts as JSONSchema.BaseSchema[] } as JSONSchema.BaseSchema));
```

The rule it copies comes from the parser's `handleIntersectionResults` at `packages/zod/src/v4/core/schemas.ts:2798`. That rule pools only root-level unrecognized keys:

```ts
    if (iss.code === "unrecognized_keys" && !iss.path?.length) {
```

A nested strict object's rejection has `path: ["k"]`, so it is never pooled and the parse fails. The fold merges the two nested strict members into one closed object over both key sets. Input `{k: {a: "x", b: "y"}}` against `z.object({ k: z.strictObject({ a: z.string() }) }).and(z.object({ k: z.strictObject({ b: z.string() }) }))`:

```pycon
# main
nested-strict {"allOf":[…"k":{…"properties":{"a":…},"additionalProperties":false}…, …"k":{…"properties":{"b":…},"additionalProperties":false}…]} | ajv: false | zod: false
# this PR
nested-strict {"type":"object","properties":{"k":{"type":"object","properties":{"a":{"type":"string"},"b":{"type":"string"}},"required":["a","b"],"additionalProperties":false}},…} | ajv: true | zod: false
```

An independent pass reproduced the same divergence two more ways: a nested loose member paired with a strict one (`io: "input"`), and a sibling `.catchall(z.strictObject(...))` folded against a declared strict object. The PR's 1456-fixture sweep checks only that the schema accepts what the parser produces, never that it rejects what the parser rejects, so it cannot see this direction. The nested test ("object declarations fold, matching the parser's deep merge") uses only strip objects.

> 🔧 **Fix:** the pooled-closedness rule applies only where the parser pools, at the intersection's own level. Nested members keep their own closedness, so a nested strict pair stays unsatisfiable exactly as the parser makes it. Strip-object nesting still folds as it does now.

---

### 🟡 3 · An override that wrote `anyOf`/`oneOf` is silently overwritten

`packages/zod/src/v4/core/to-json-schema.ts:540` · An `override` that adds a union keyword to an intersection loses that constraint without notice. That contradicts the description's "an override also wins … the fold stands down rather than overwriting it".

The stand-down check covers only the four object keywords:

```ts
  for (const key of FOLDABLE_KEYS) if (key in json) return;
```

The distribution branch then writes the union keyword it chose over whatever is already there:

```ts
    folded = { [keyword]: branches } as JSONSchema.BaseSchema;
  }
  if (!folded) return;

  delete json.allOf;
  assignProps(json, folded);
```

Take `z.object({ a: z.string() }).and(z.union([z.object({ v: z.string() }), z.object({ c: z.number() })]))` with an override that sets `jsonSchema.anyOf = [{ required: ["zzz"] }]`. On main the output keeps that `anyOf` beside the `allOf`. On this PR it holds only the distributed `anyOf`, and `{a: "x", v: "y"}` now validates where the override meant to reject it. Separately, a finder showed that because the decline is decided per carrier, an override on a `z.lazy` wrapper makes only that copy decline: the same intersection is emitted folded at one site and as the unsatisfiable `allOf` at another.

> 🔧 **Fix:** the fold stands down on every keyword it would write, including the union keywords. An override's keywords survive unchanged, and an intersection with no override still distributes.

---

### 🔵 4 · A record member folds on draft-04 and OpenAPI 3.0

`packages/zod/src/v4/core/to-json-schema.ts:540` · The description says a `z.record()` member declines and the output is "identical on every target". But the decline depends on `propertyNames`, and the record processor emits that only on two targets.

`recordProcessor` at `packages/zod/src/v4/core/json-schema-processors.ts:489`:

```ts
    if (ctx.target === "draft-07" || ctx.target === "draft-2020-12") {
      json.propertyNames = process(def.keyType, ctx as any, {
```

Without `propertyNames`, a record is `{type, additionalProperties}`. Every keyword is in `FOLDABLE_KEYS`, so it folds as if it were a catchall object. The description's own example, `z.object({ a: z.number() }).and(z.record(z.string(), z.number()))`, keeps its `allOf` on draft-2020-12 and draft-07. On draft-04 and openapi-3.0 it folds to `{"type":"object","properties":{"a":{"type":"number"}},"required":["a"],"additionalProperties":{"type":"number"}}`. Is folding records on the older targets intended? If it is, the record reading has to be right there, including `required` from enum keys. If not, the decline needs a target-independent signal.

> 🔧 **Fix:** whether a record member folds is the same on every target, and the result is pinned by a test on draft-04 or openapi-3.0.

---

### 🟡 5 · Several fold and decline branches have no test

`packages/zod/src/v4/core/to-json-schema.ts` changes, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| a union member carrying an annotation | `z.object({a}).and(z.union([…]).describe("U"))` | `allOf` is kept and `description: "U"` survives |
| an override writing `type`, `properties` or `required` (only `additionalProperties` is tested) | an override setting `type: "object"` on the intersection | the fold declines |
| "innermost first" ordering of `ctx.intersections` | `z.object({a}).and(z.lazy(() => z.object({b}).and(z.object({c}))))` | folds flat to `a, b, c`; reversing the iteration left the `intersection` and `linear time` tests (81) green |
| a union branch that fails to fold for a reason other than `null` | a union with one branch carrying `.describe()` | the whole intersection keeps its `allOf` |
| two different catchalls over declared sibling keys | `z.object({a}).catchall(T1).and(z.object({b}).catchall(T2))` | `a` carries `T2` and `b` carries `T1` |

> 🔧 **Fix:** each row has a test that goes red with the corresponding branch reverted.

---

Out of scope, but worth a look: `JSONSchemaGenerator` emitting twice from one context now sees the first emit's folded `seen.schema`. A second `emit(…, { reused: "ref" })` returns the intersection inline next to a `$defs` entry nothing references. This follows `flattenRef`'s existing in-place mutation, which predates this change.
