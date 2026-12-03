## 🟠 Ship after #1.

Fix #1 before merging: with it, an intersection can produce a JSON Schema that validators refuse to compile. Close #2 and #3 in this PR if you can; #4 is the missing tests.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | A key named `constructor`, `toString` or `valueOf` produces a schema that won't compile | `packages/zod/src/v4/core/to-json-schema.ts:496` |
| 2 | 🟡 DESIGN | Nested objects are now pooled like top-level ones, so the schema accepts values the parser rejects | `packages/zod/src/v4/core/to-json-schema.ts:500` |
| 3 | 🟡 DESIGN | Spreading the intersection over a union overwrites an `anyOf`/`oneOf` the user put on the intersection | `packages/zod/src/v4/core/to-json-schema.ts:540` |
| 4 | 🟡 DESIGN | Several fold paths have no test | `packages/zod/src/v4/core/to-json-schema.ts` |

---

### 🔴 1 · A key named `constructor`, `toString` or `valueOf` produces a schema that won't compile

`packages/zod/src/v4/core/to-json-schema.ts:496` · Any intersection with a member key named after an `Object.prototype` member now produces a schema that ajv refuses to compile. Before this change, ajv compiled it.

`foldObjects` looks up each key in every member's plain `properties` object, at `to-json-schema.ts:496`:

```ts
        const part = other.properties?.[key] ?? undeclaredConstraint(other);   // ← inherited Object.prototype.constructor, not undefined
        if (part === null || part === undefined) continue;
```

The member that doesn't declare `constructor` hands back the inherited function. That function becomes a second "part" and serializes to `null` inside `allOf`. Because the `??` stops at the function, a sibling's catchall is also never applied to that key. Six lines earlier the same function guards the outer lookup against `__proto__` with `hasOwnProperty`, at `to-json-schema.ts:491`, but this lookup has no such guard:

```ts
      // `in` would report a `__proto__` key as already present via the prototype chain and skip it.
      if (Object.prototype.hasOwnProperty.call(properties, key)) continue;
```

The input `z.object({ constructor: z.string() }).and(z.object({ b: z.number() }))`, converted with `z.toJSONSchema` and compiled with ajv 8.20.0 in each tree:

```text
# main
[{"type":"object","properties":{"constructor":{"type":"string"}},...},{...b...}]
compile ok
# this PR
{"constructor":{"allOf":[{"type":"string"},null]},"b":{"type":"number"}}
compile error: schema is invalid: data/properties/constructor/allOf/1 must be object,boolean
```

> 🔧 **Fix:** The fold treats a member as declaring a key only when the key is its own property, so every key name folds into a valid subschema and a sibling catchall still constrains it. The existing `__proto__` test must keep passing.

---

### 🟡 2 · Nested objects are now pooled like top-level ones, so the schema accepts values the parser rejects

`packages/zod/src/v4/core/to-json-schema.ts:500` · A consumer that validates with the emitted schema accepts objects that `parse` then rejects, whenever both members declare the same key as a strict object.

When two members declare the same key, the diff merges the parts by calling the same root-level rule again, at `to-json-schema.ts:500`:

```ts
      const merged =
        parts.length === 1
          ? parts[0]!
          : (foldObjects(parts) ?? ({ allOf: parts as JSONSchema.BaseSchema[] } as JSONSchema.BaseSchema));   // ← "closed only if every member is closed", one level down
```

The parser only pools a rejected key when it is at the top level, in `handleIntersectionResults` at `packages/zod/src/v4/core/schemas.ts:2797`. A nested strict object's rejection carries a path, so it goes straight to the issues:

```ts
    if (iss.code === "unrecognized_keys" && !iss.path?.length) {
```

Once emitted, strip and strict objects both show up as `additionalProperties: false`, so the fold can't tell them apart below the top level. Test the input `z.object({ o: z.strictObject({ x }) }).and(z.object({ o: z.strictObject({ y }) }))` against the value `{ o: { x: "1", y: "2" } }`:

```text
# main
zod: false ajv: false
# this PR
zod: false ajv: true
```

The same thing happens when a catchall of strict objects folds into a sibling's object key. The PR description's sweep only checks that the schema accepts what the parser produces, so it can't catch a schema that accepts too much.

> 🔧 **Fix:** Below the top level, a merged key is never more permissive than the parser: a nested strict member's closedness survives the fold. The nested strip-object merge in "a key both members declare has to satisfy both" must keep passing.

---

### 🟡 3 · Spreading the intersection over a union overwrites an `anyOf`/`oneOf` the user put on the intersection

`packages/zod/src/v4/core/to-json-schema.ts:540` · An `anyOf`/`oneOf` written onto the intersection with `.meta()` or `override` is silently dropped, so the schema gets looser. The PR description says the fold steps aside for exactly this kind of deliberate edit.

The guard that decides whether to step aside only checks the four object keywords, at `to-json-schema.ts:540`:

```ts
  for (const key of FOLDABLE_KEYS) if (key in json) return;
```

The union path then writes a keyword outside that set, and `assignProps` overwrites whatever is already there, at `to-json-schema.ts:555`:

```ts
    folded = { [keyword]: branches } as JSONSchema.BaseSchema;   // ← "anyOf" / "oneOf"
  }
  if (!folded) return;

  delete json.allOf;
  assignProps(json, folded);   // ← replaces the user's anyOf
```

I ran `z.object({ a }).and(z.union([z.object({ x }), z.object({ y })])).meta({ anyOf: [{ required: ["a"] }] })` in each tree. On `main` the output keeps `"anyOf":[{"required":["a"]}]` next to the `allOf`. On this PR, the only `anyOf` left is the one holding the two folded branches. The guard serves two purposes: it lists the keywords a member may hold, and it is meant to cover every keyword the fold writes. On the union path it no longer covers the second.

> 🔧 **Fix:** The fold steps aside whenever the intersection already holds any keyword it would write, including the union keyword. The existing "an override that writes object keywords wins over the fold" test must keep passing.

---

### 🟡 4 · Several fold paths have no test

`packages/zod/src/v4/core/to-json-schema.ts` changes, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| A union member with an annotation steps aside | `z.object({ n }).and(z.union([z.object({ v }), z.object({ c })]).describe("U"))` | `allOf` is kept and `description: "U"` survives. Deleting the `Object.keys(union).length !== 1` check fails no test in the `-t "intersection"` run, and then the description is silently dropped |
| A wrapper that shares the intersection's `allOf` folds | `const K = A.and(B); z.object({ o: K.optional() })` | `properties.o` is a folded object. Only the `z.lazy` assertion catches a broken copy-folding step, and a probe showed `.optional()` left as an unsatisfiable `allOf` |
| A nested strict key (finding #2) | `{ o: strictObject({ x }) } & { o: strictObject({ y }) }` | the schema rejects `{ o: { x, y } }`, as `parse` does |
| An `anyOf` on the intersection (finding #3) | `A.and(z.union([X, Y])).meta({ anyOf: [...] })` | the user's `anyOf` is still in the output |

> 🔧 **Fix:** Each row has a test that fails with the change reverted, and the existing intersection tests keep passing.

---

Out of scope, but worth a look: on draft-07 and openapi-3.0, an intersection that refines an extracted one (`J = A.and(B).meta({ id: "J" }); J.describe("x")`) still comes out as an unsatisfiable `allOf`. That's because `flattenRef` pushes the `$ref` into the intersection's own `allOf`, so this case doesn't get the "identical on every target" output. It was just as broken before this change.
