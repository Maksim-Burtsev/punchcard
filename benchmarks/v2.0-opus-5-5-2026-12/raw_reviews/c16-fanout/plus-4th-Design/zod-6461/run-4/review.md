## 🟠 Ship after #1…#3.

This change fixes most of the old unsatisfiable `allOf` output, but #1–#3 make conversion worse than before on inputs where the old output was correct, so they block the merge. #4 and #5 can follow.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Nested strict objects lose their closedness, so the schema accepts values the parser rejects | `packages/zod/src/v4/core/to-json-schema.ts:501` |
| 2 | 🔴 BLOCKER | Distributing over a union mixes the base's keys into every branch, so `z.xor` rejects valid data and `z.union` accepts invalid data | `packages/zod/src/v4/core/to-json-schema.ts:553` |
| 3 | 🔴 BLOCKER | A key named after an `Object.prototype` member produces a document that validators refuse to compile | `packages/zod/src/v4/core/to-json-schema.ts:496` |
| 4 | 🟡 DESIGN | On draft-07, draft-04 and OpenAPI 3.0, a wrapped named intersection still emits the unsatisfiable `allOf` | `packages/zod/src/v4/core/to-json-schema.ts:589` |
| 5 | 🟡 DESIGN | The fold's ordering and decline paths have no test | `packages/zod/src/v4/core/to-json-schema.ts` |

---

### 🔴 1 · Nested strict objects lose their closedness, so the schema accepts values the parser rejects

`packages/zod/src/v4/core/to-json-schema.ts:501` · When both sides declare the same object-valued key, the fold applies top-level key pooling to that nested object too. The parser does not, so downstream validators accept data that zod rejects. Before this change they agreed.

When both members declare a key, `foldObjects` recurses into the two declared schemas at `to-json-schema.ts:501`:

```ts
      const merged =
        parts.length === 1
          ? parts[0]!
          : (foldObjects(parts) ?? ({ allOf: parts as JSONSchema.BaseSchema[] } as JSONSchema.BaseSchema)); // ← pools nested keys too
```

The parser only pools unrecognized keys that sit at the intersection's own level. `handleIntersectionResults` at `schemas.ts:2798` filters on an empty path:

```ts
    if (iss.code === "unrecognized_keys" && !iss.path?.length) { // ← nested issues are never pooled
```

The schema below is `z.object({ k: z.strictObject({ p }) }).and(z.object({ k: z.strictObject({ q }) }))`, tested with `{ k: { p, q } }` and checked with ajv 8.20.0:

```text
# main
nested parse: false schema: false
# this PR
nested parse: false schema: true
```

The same divergence shows up with a loose member on one side and a strict one on the other, and with `io: "input"`. The description's sweep only checks that values the parser produces are accepted, never that values it rejects are refused, so it cannot see this.

> 🔧 **Fix:** a nested object-valued key keeps each side's closedness the way the parser applies it, so a value the parser rejects is rejected by the schema. The existing test for nested strip objects (whose emitted schema is closed in output mode) still folds.

---

### 🔴 2 · Distributing over a union mixes the base's keys into every branch, so `z.xor` rejects valid data and `z.union` accepts invalid data

`packages/zod/src/v4/core/to-json-schema.ts:553` · Users of `base.and(z.xor([...]))` get a schema that rejects values zod accepts. Users of `base.and(z.union([...]))` with strict branches get a schema that accepts values zod rejects. Before this change, both cases agreed with the parser.

The distribution folds the base into each branch as if the intersection pooled keys with each branch separately (`to-json-schema.ts:553`):

```ts
    const branches = (union[keyword] as JSONSchema._JSONSchema[]).map((branch) => foldObjects([...rest, branch])); // ← base pooled into every branch
```

The parser does not work that way. A union passes a branch's `unrecognized_keys` issue up to the intersection only when exactly one branch survives, and `z.xor` counts a branch as matching only if it has no issues at all. The input below is `z.strictObject({ a }).and(z.xor([z.looseObject({ x: optional }), z.strictObject({ y: optional })]))` with `{ a: "1" }`; after the fold, both `oneOf` branches match it:

```text
# main
xor parse: true schema: true
# this PR
xor parse: true schema: false
```

The other direction was also run. For `z.object({ a }).and(z.union([z.strictObject({ x }), z.strictObject({ y: optional })]))` with `{ a, x }`, the parser and main both reject the value, and this PR accepts it.

> 🔧 **Fix:** distribute only when the folded branches accept exactly the values the parser accepts. In particular, keep `oneOf` branches exclusive and keep strict branches strict when the union is not reduced to a single surviving branch. The discriminated-union case the tests pin keeps folding.

---

### 🔴 3 · A key named after an `Object.prototype` member produces a document that validators refuse to compile

`packages/zod/src/v4/core/to-json-schema.ts:496` · A schema with a key such as `constructor` or `toString` now produces JSON Schema that ajv will not compile. Main produced a valid document for the same schema.

The merge reads each member's property with a plain index at `to-json-schema.ts:496`, so a member that does not declare the key returns the inherited `Object.prototype` value:

```ts
        const part = other.properties?.[key] ?? undeclaredConstraint(other); // ← inherited `constructor` is a function, not undefined
```

That function becomes a second `allOf` part and serializes as `null`. The input below is `z.object({ constructor: z.string() }).and(z.object({ b: z.number() }))` with `{ constructor: "c", b: 1 }`:

```text
# main
ctor parse: true schema: false
# this PR
ctor parse: true schema: COMPILE FAIL: schema is invalid: data/properties/constructor/allOf/1 must be object,boolean
```

The diff guards this exact hazard two lines earlier with `hasOwnProperty` on the accumulator, but not on this lookup. For a `__proto__` key, the same read returns `Object.prototype`, which emits `{ allOf: [{type:"string"}, {}] }` and drops a sibling catchall's constraint. The `__proto__` test only checks own-ness and `required`, never the value.

> 🔧 **Fix:** a member's property is looked up by own key only. A key that one member declares folds to that declaration plus any sibling catchall constraint, whatever the key's name.

---

### 🟡 4 · On draft-07, draft-04 and OpenAPI 3.0, a wrapped named intersection still emits the unsatisfiable `allOf`

`packages/zod/src/v4/core/to-json-schema.ts:589` · On older targets, a `.describe()` (or similar) copy of an intersection with an `id` still emits the original bug, which contradicts "the output is identical on every target". On draft 2020-12, the same copy gets a `$ref` plus an inlined folded duplicate of the def it references.

The fold finds its targets by the identity of the `allOf` array the processor recorded. On older targets, `flattenRef` appends the parent's `$ref` into that same array at `to-json-schema.ts:589`:

```ts
      if (refSchema.$ref && (ctx.target === "draft-07" || ctx.target === "draft-04" || ctx.target === "openapi-3.0")) {
        // older drafts can't combine $ref with other properties
        schema.allOf = schema.allOf ?? [];
        schema.allOf.push(refSchema); // ← same array the fold later reads; a `$ref` member makes it decline
```

This input was run: `Iid = A.and(B).meta({ id: "Iid" })` inside `z.object({ p: Iid, q: Iid.describe("child") })`, with two closed members. On draft-07, `q` emits `allOf: [A closed, B closed, { $ref }]` and ajv rejects the valid value. On 2020-12 it is accepted. Main was also unsatisfiable there, so this is an unfinished fix rather than a regression. The real problem is that the fold depends on another pass not mutating the array it uses as a handle.

> 🔧 **Fix:** a member that `flattenRef` added does not stop the fold of the members the intersection itself declared. A declared `$ref` member still declines, as it does now, and every target emits the same accepted set.

---

### 🟡 5 · The fold's ordering and decline paths have no test

`packages/zod/src/v4/core/to-json-schema.ts` and `json-schema-processors.ts` change, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| innermost-first fold order | `A.and(B.and(C).optional())`, all closed | one closed object with `a`, `b`, `c` (the "nested" test is flattened by `isSimpleIntersection` first, so the order is never exercised) |
| a union carrying an annotation declines | `A.and(z.union([B, C]).describe("u"))` | the `allOf` is kept and `description: "u"` survives |
| a record member declines | `z.object({ a }).and(z.record(z.string(), z.number()))` | the `allOf` keeps both members as written (the current case only asserts length 2) |
| the fold on a non-2020 target | the two-closed-object intersection with `target: "draft-07"` | a single closed object (the "identical on every target" test compares targets with each other, so it passes with no fold at all) |
| input-side default with a sibling catchall | `z.object({ a: z.string().default("d") }).and(z.object({ b: z.number() }).catchall(z.number()))`, `io: "input"` | `a` carries both constraints, as the description documents |

> 🔧 **Fix:** each row has a test that fails when the matching branch of `foldIntersection` or `foldObjects` is reverted. The existing intersection snapshots keep passing.

Out of scope, but worth a look: the description's 4×4 mode table holds only for `io: "output"`. With `io: "input"`, a plain `z.object` emits no `additionalProperties`, so `object & object` folds open. That still matches the parser.

One note on how this ran: one of the finders ran the full v4 test suite in the throwaway head worktree, despite your instruction not to. I didn't use that run as evidence. The scratch worktrees have been removed, and your repository is unchanged.
