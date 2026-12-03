## 🟠 Ship after #1, #2, #3.

Findings #1–#3 must be fixed before merge: in each, the emitted schema is now wrong or won't compile for inputs that base handled correctly. #4 and #5 can follow.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Folding a shared key's nested strict objects accepts values the parser rejects | `packages/zod/src/v4/core/to-json-schema.ts:500` |
| 2 | 🔴 BLOCKER | Distributing over a `z.xor` merges each option's closedness and breaks `oneOf`'s exactly-one rule | `packages/zod/src/v4/core/to-json-schema.ts:549` |
| 3 | 🔴 BLOCKER | A property named `constructor` (or any `Object.prototype` name) produces a document ajv refuses to compile | `packages/zod/src/v4/core/to-json-schema.ts:495` |
| 4 | 🟡 DESIGN | The fold rewrites emit state in place, so a second `JSONSchemaGenerator.emit` returns output that depends on the first | `packages/zod/src/v4/core/to-json-schema.ts:664` |
| 5 | 🟡 DESIGN | The fold's ordering and `$defs` carrier paths have no test | `packages/zod/src/v4/core/to-json-schema.ts` |

---

### 🔴 1 · Folding a shared key's nested strict objects accepts values the parser rejects

`packages/zod/src/v4/core/to-json-schema.ts:500` · Anyone validating with the emitted schema now accepts objects that `parse` rejects, where base agreed with the parser.

When both members declare the same key, `foldObjects` folds their subschemas again, which pools their keys one level down:

```ts
      const merged =
        parts.length === 1
          ? parts[0]!
          : (foldObjects(parts) ?? ({ allOf: parts as JSONSchema.BaseSchema[] } as JSONSchema.BaseSchema));
```

The parser only pools at the top level. `handleIntersectionResults` reconciles an `unrecognized_keys` issue only when it has no path, at `packages/zod/src/v4/core/schemas.ts:2798`:

```ts
    if (iss.code === "unrecognized_keys" && !iss.path?.length) {
```

A nested `strictObject` reports its unknown key at path `["x"]`, so the parser keeps that issue as an error. The fold instead emits one closed `x` with both keys. Here `s = z.object({ x: z.strictObject({ p: z.number() }) }).and(z.object({ x: z.strictObject({ q: z.number() }) }))`, the input is `{ x: { p: 1, q: 1 } }`, and the emitted schema is checked with ajv 8.20.0:

```pycon
# main
nested strict parser: false schema: false
# this PR
nested strict parser: false schema: true
```

The new test "a key both members declare has to satisfy both" pins this nested fold, but only with strip objects.

> 🔧 **Fix:** a shared key's subschemas are pooled only where the parser pools them. Nested strict or loose members either keep an `allOf` or carry their own closedness. Strip members still fold as the existing test expects.

---

### 🔴 2 · Distributing over a `z.xor` merges each option's closedness and breaks `oneOf`'s exactly-one rule

`packages/zod/src/v4/core/to-json-schema.ts:549` · For an intersection with a `z.xor`, the emitted `oneOf` now rejects valid values and accepts invalid ones, both of which base got right.

The union branch of `foldIntersection` handles `oneOf` and `anyOf` the same way, folding the base into every option:

```ts
    const union = unions[0]!;
    const keyword = UNION_KEYS.find((k) => Array.isArray(union[k]))!;
    if (Object.keys(union).length !== 1) return;
    const rest = allOf.filter((m) => m !== union);
    const branches = (union[keyword] as JSONSchema._JSONSchema[]).map((branch) => foldObjects([...rest, branch]));
    if (branches.some((b) => !b)) return;
    folded = { [keyword]: branches } as JSONSchema.BaseSchema;
```

After the fold, an option is closed only when the base is closed too. That changes how many options a value matches, which is what `oneOf` counts. The xor parser does not reconcile unknown keys raised inside an option. The run below used these schemas:

- `strict & xor` is `z.strictObject({ a: z.number() }).and(z.xor([z.strictObject({ k: z.number() }), z.strictObject({ j: z.number() })]))`.
- `loose & xor` is `z.looseObject({ a: z.number() }).and(z.xor([z.looseObject({ k: z.number() }), z.strictObject({ k: z.number() })]))`.
- Both were run on `{ a: 1, k: 1 }`.

```pycon
# main
strict & xor parser: false schema: false
loose & xor parser: true schema: true
# this PR
strict & xor parser: false schema: true
loose & xor parser: true schema: false
```

The only `oneOf` test uses a discriminated union, whose options are mutually exclusive anyway, so it cannot see this.

> 🔧 **Fix:** distributing over a `oneOf` never changes how many options a value matches; if that can't be guaranteed, the `oneOf` case declines. The `anyOf` and discriminated-union distribution tests keep passing.

---

### 🔴 3 · A property named `constructor` (or any `Object.prototype` name) produces a document ajv refuses to compile

`packages/zod/src/v4/core/to-json-schema.ts:495` · A user whose object has a key such as `constructor`, `toString` or `valueOf` gets an invalid JSON Schema, where base produced a valid one.

The diff protects the merged map against inherited keys, but the lookup into each member's `properties` two lines below has no such guard:

```ts
      for (const other of objects) {
        const part = other.properties?.[key] ?? undeclaredConstraint(other);
```

A member that does not declare `constructor` returns the inherited `Object` function as a "part". The nested fold rejects it, so it lands in an `allOf` and serializes as `null`. For `z.object({ constructor: z.string() }).and(z.object({ b: z.number() }))`, the emitted `properties` and the ajv compile result are:

```pycon
# main
[{"type":"object","properties":{"constructor":{"type":"string"}},...},{...}]
compiles
# this PR
{"constructor":{"allOf":[{"type":"string"},null]},"b":{"type":"number"}}
ajv: schema is invalid: data/properties/constructor/allOf/1 must be object,boolean
```

The same lookup means a `__proto__` key picks up `Object.prototype` and never reaches the sibling's catchall constraint.

> 🔧 **Fix:** a member contributes a part for a key only when it declares that key as its own property. Otherwise it contributes its catchall constraint. The existing `__proto__` test keeps passing.

---

### 🟡 4 · The fold rewrites emit state in place, so a second `JSONSchemaGenerator.emit` returns output that depends on the first

`packages/zod/src/v4/core/to-json-schema.ts:664` · Callers of the legacy generator who emit the same schema twice with different options get output that depends on what they emitted before.

The fold runs at the end of `finalize` and rewrites the stored `seen.schema`/`seen.def` objects in place:

```ts
    if (ctx.intersections.length) {
      const carriers = new Map<JSONSchema.BaseSchema[], JSONSchema.BaseSchema[]>();
      for (const seen of ctx.seen.values()) {
        for (const json of [seen.schema, seen.def]) {
```

`JSONSchemaGenerator.emit` resets its guards so that every pass re-runs when `reused` or `cycles` changes. The fold cannot re-run, because the `allOf` it would act on was already deleted. The input was `S = z.object({ x: A.and(B), y: A })`, where `A = z.object({ a: z.string() })` and `B = z.object({ b: z.number() })`. Below are the `x` properties from `emit(S)` followed by `emit(S, { reused: "ref" })` on one generator, and then `emit(S, { reused: "ref" })` on a fresh generator:

```pycon
# this PR, second emit on the same generator
"x":{"type":"object","properties":{"a":{"type":"string"},"b":{"type":"number"}},...}
# this PR, fresh generator
"x":{"allOf":[{"$ref":"#/$defs/__schema0"},{"type":"object","properties":{"b":{"type":"number"}},...}]}
```

Base printed the same output both ways. The second emit leaves `A` inlined as a copy instead of a `$ref`, which is exactly the outcome the PR says it avoids for extracted members.

> 🔧 **Fix:** repeated emits from one generator match a fresh generator's output for the same options. Single-shot `toJSONSchema` output stays as it is.

---

### 🟡 5 · The fold's ordering and `$defs` carrier paths have no test

`packages/zod/src/v4/core/to-json-schema.ts` changes, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| Nested intersections fold innermost first | `z.object({ k: A.and(B) }).and(z.object({ k: C.and(D) }))` | `k` is a single object, not an `allOf` of `allOf`s |
| An intersection body carried through `seen.def` in a single-schema conversion | `z.object({ x: A.and(B).meta({ id: "AB" }) })` | `$defs.AB` is the folded object |
| A union member carrying an annotation declines | `A.and(z.union([X, Y]).describe("U"))` | the `allOf` and `"description": "U"` survive |
| Repeated generator emits | `emit(S)` then `emit(S, { reused: "ref" })` | equals a fresh generator's `emit(S, { reused: "ref" })` |

> 🔧 **Fix:** each row has a test that goes red if its branch is reverted. The existing intersection-folding tests keep passing.

Out of scope, but worth a look: the new linear-time test compares two timings (`folded.elapsed < plain.elapsed*4+100`), and that could flake on a loaded CI machine.
