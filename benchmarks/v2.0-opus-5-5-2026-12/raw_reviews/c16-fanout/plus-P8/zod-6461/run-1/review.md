## 🟠 Ship after #1, #2.

Findings #1 and #2 must be fixed before merge. The first makes the emitted document impossible to compile, and the second makes it accept values the parser rejects. Findings #3–#6 can follow, ideally in this same PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | A property named `constructor` or `toString` emits `null` into the schema, and the document no longer compiles | `packages/zod/src/v4/core/to-json-schema.ts:496` |
| 2 | 🔴 BLOCKER | Folding one level down pools nested object keys, which the parser never does, so the schema accepts values the parser rejects | `packages/zod/src/v4/core/to-json-schema.ts:503` |
| 3 | 🟡 DESIGN | Distributing over a union pools keys per branch, which the parser's union does not pass through | `packages/zod/src/v4/core/to-json-schema.ts:553` |
| 4 | 🟡 DESIGN | The override guard protects four keywords, but the fold also writes `anyOf`/`oneOf` | `packages/zod/src/v4/core/to-json-schema.ts:540` |
| 5 | 🔵 QUESTION | Whether a member folds depends on the target, contrary to "identical on every target" | `packages/zod/src/v4/core/json-schema-processors.ts:489` |
| 6 | 🟡 DESIGN | Several fold and decline paths have no test | `packages/zod/src/v4/core/to-json-schema.ts` |

---

### 🔴 1 · A property named `constructor` or `toString` emits `null` into the schema, and the document no longer compiles

`packages/zod/src/v4/core/to-json-schema.ts:496` · Anyone who intersects an object declaring `constructor`, `toString` or `hasOwnProperty` with an object that doesn't gets a JSON Schema that ajv refuses to compile. Base emitted a valid document for the same input.

The diff guards `__proto__` with an own-property check when it writes `properties`. The read from each member, two lines further down, uses plain indexing, so the prototype chain answers for the member that doesn't declare the key:

```ts
      if (Object.prototype.hasOwnProperty.call(properties, key)) continue;
      // ...
      const parts: JSONSchema._JSONSchema[] = [];
      for (const other of objects) {
        const part = other.properties?.[key] ?? undeclaredConstraint(other); // ← inherited Object.prototype.constructor
```

The inherited function becomes a `part` and lands in `allOf`, and serialization turns it into `null`. I ran `z.object({ constructor: z.string() }).and(z.object({ b: z.string() }))` through `z.toJSONSchema` and ajv 8.20.0 in both trees:

```
# main
constructor key | zod: true | ajv: false
# this PR
constructor key | zod: true | ajv: compile error: schema is invalid: data/properties/constructor/allOf/1 must be object,boolean
{"constructor":{"allOf":[{"type":"string"},null]},"b":{"type":"string"}}
```

The same thing happens with `toString` and `hasOwnProperty`. A `__proto__` key gets `{}` instead. When the non-declaring member has a `catchall`, the `??` never reaches it, so that member's catchall constraint is silently dropped (a finder found this by reading the code; it was not run). The protection that runs at the write was never applied to the read.

> 🔧 **Fix:** every read of a member's `properties` answers only from the member's own keys, matching the write. Inherited names fold like any other key, and the existing `__proto__` test keeps passing.

---

### 🔴 2 · Folding one level down pools nested object keys, which the parser never does, so the schema accepts values the parser rejects

`packages/zod/src/v4/core/to-json-schema.ts:503` · A client validating with the emitted schema accepts payloads that the Zod parser then rejects. Base rejected them in both places.

The description justifies the fold with the parser's rule: a key is unrecognized only when every side rejects it. That rule lives in `handleIntersectionResults`, and it pools only issues at the intersection's own level (`packages/zod/src/v4/core/schemas.ts:2798`):

```ts
    if (iss.code === "unrecognized_keys" && !iss.path?.length) { // ← only path [] is pooled
      unrecIssue ??= iss;
      keys = iss.keys as string[];
```

The diff copies that rule into the emitter and applies it recursively to every key that both members declare:

```ts
      const merged =
        parts.length === 1
          ? parts[0]!
          : (foldObjects(parts) ?? ({ allOf: parts as JSONSchema.BaseSchema[] } as JSONSchema.BaseSchema)); // ← nested pooling
```

I ran `z.object({ k: z.strictObject({ a: z.string() }) }).and(z.object({ k: z.strictObject({ b: z.string() }) }))` on the value `{ k: { a: "1", b: "2" } }`:

```
# main
nested strict | zod: false | ajv: false
# this PR
nested strict | zod: false | ajv: true
{"k":{"type":"object","properties":{"a":{"type":"string"},"b":{"type":"string"}},"required":["a","b"],"additionalProperties":false}}
```

Finders reproduced the same over-acceptance in three more cases: strip plus strict under a shared key, a catchall whose value is a strict object, and a shared key nested one array deeper. The 1456-fixture sweep in the description only checks that parsed values are accepted, so it cannot see a schema that accepts too much.

> 🔧 **Fix:** a nested key is folded only where the parser pools, which is the intersection's own level. Below it, closed members stay separately closed, and the top-level fold and the mode table keep their current output.

---

### 🟡 3 · Distributing over a union pools keys per branch, which the parser's union does not pass through

`packages/zod/src/v4/core/to-json-schema.ts:553` · With strict union branches, the distributed `oneOf`/`anyOf` accepts values the parser rejects. Base rejected them.

The distribution in `foldIntersection` folds the rest of the members into each branch independently:

```ts
    const branches = (union[keyword] as JSONSchema._JSONSchema[]).map((branch) => foldObjects([...rest, branch])); // ← pools rest's keys into every branch
```

When more than one branch survives, the parser's union reports `invalid_union`, and the intersection does not pool that issue. I ran `z.strictObject({ a: z.string() }).and(z.union([X, Y]))`, where `X = z.strictObject({ x: z.string().optional() })` and `Y = z.strictObject({ y: z.string().optional() })`, on `{ a: "1" }`:

```
# main
strict & union(strict,strict) | zod: false | ajv: false
# this PR
strict & union(strict,strict) | zod: false | ajv: true
```

Finders reproduced the same disagreement for `z.xor` with strict branches and for a loose base. When exactly one branch fails only on keys, the parser passes that branch's issues through and the two agree. That makes the parser's behavior here arguably the odd one, which is why this is a design note and not a blocker. The PR does claim parity with the parser, though, and this shape loses it.

> 🔧 **Fix:** distribute only where the parser's union lets the branch's unrecognized keys reach the intersection, and decline otherwise. Discriminated-union and non-strict branches keep folding as they do now.

---

### 🟡 4 · The override guard protects four keywords, but the fold also writes `anyOf`/`oneOf`

`packages/zod/src/v4/core/to-json-schema.ts:540` · An override that wrote `anyOf` onto an intersection loses it silently when the intersection distributes over a union.

`foldIntersection` stands down only when the override wrote one of the object keywords. On the union path it then writes the union keyword over whatever was there:

```ts
  for (const key of FOLDABLE_KEYS) if (key in json) return; // ← anyOf/oneOf not checked
  // ...
    folded = { [keyword]: branches } as JSONSchema.BaseSchema;
  // ...
  delete json.allOf;
  assignProps(json, folded); // ← overwrites an override's anyOf
```

A finder ran an override that sets `jsonSchema.anyOf = [{ required: ["a"] }, { required: ["b"] }]` on `A.and(z.union([X, Y]))`. Base kept that `anyOf` next to the `allOf`. This PR emitted only the distributed `anyOf`, and the user's alternative was gone. The guard's list and the set of keys the fold writes are two copies of one fact, and they already disagree. The description says "an `override` also wins".

> 🔧 **Fix:** the fold never overwrites a keyword already present on the intersection. Any keyword it would write counts toward the decline, and the existing "override that writes object keywords wins" test keeps passing.

---

### 🔵 5 · Whether a member folds depends on the target, contrary to "identical on every target"

`packages/zod/src/v4/core/json-schema-processors.ts:489` · On draft-04 and OpenAPI 3.0, a `z.record()` member folds even though the description says records decline. On draft-07, a described clone of an extracted intersection stays unsatisfiable while draft-2020-12 fixes it.

The record processor emits `propertyNames` only on two targets:

```ts
    if (ctx.target === "draft-07" || ctx.target === "draft-2020-12") {
      json.propertyNames = process(def.keyType, ctx as any, {
```

On the other two targets the record has only whitelisted keywords left, so the fold treats it as a `.catchall()` object. A finder confirmed that `z.object(...).and(z.record(z.string(), z.number()))` emits `allOf` on draft-07 and a fold on draft-04 and OpenAPI 3.0. Separately, `flattenRef` pushes a `$ref` into a child's shared `allOf` on older drafts before the fold runs. A finder showed that `I.describe("d")`, with `I` given `.meta({ id })`, stays `allOf: [closedA, closedB, $ref]` on draft-07, and ajv rejects valid data at `/q`. Both cases come from deciding membership by reading emitted keywords, and those keywords vary by target. Is the record fold on older targets intended, and is the draft-07 clone case a known gap?

> 🔧 **Fix:** a Zod member folds or declines the same way on every target, or the description names the targets where it differs. The draft-2020-12 output stays as it is.

---

### 🟡 6 · Several fold and decline paths have no test

`packages/zod/src/v4/core/to-json-schema.ts` changes, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| a union that carries an annotation declines | `A.and(z.union([X, Y]).describe("U"))` | `allOf` keeps two members and `description: "U"` survives |
| a nested intersection under a shared key folds before the outer one | `z.object({ k: P.and(Q) }).and(z.object({ k: R }))` | `k` is a single object over p, q and r |
| every carrier of a reused intersection folds | `z.object({ x: I, y: I.optional(), w: I.default(v) })` | `y` and `w` fold like `x` |
| the record decline from the description's own example | `z.object({ a: z.number() }).and(z.record(z.string(), z.number()))` | `allOf` keeps two members |
| an override writing `type`, `properties` or `required` on the intersection | an override setting `required` on `A.and(B)` | the fold declines and the override's `required` survives |
| the fold hoisted out of the registry-linearity guard | the fold block moved outside `if (!ctx.external \|\| …)` | the linear-time test fails reliably; a finder's run of that mutant failed it in two of three vitest projects and passed in one |

> 🔧 **Fix:** each row has a test that goes red with the guarded behavior reverted, and the existing intersection snapshots keep passing.

---

Out of scope: an annotated inner intersection (`.describe()` or `.meta({ title })`) folds first, then blocks the outer fold, which stays unsatisfiable as before. It's worth a follow-up.
