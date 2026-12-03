## 🟠 Ship after #1.

Finding #1 must be fixed before merge. It is a regression: the emitted schema now accepts nested values that the parser rejects. #2–#4 can follow in a later change.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | The shared-key merge pools nested objects that the parser keeps separate, so the schema accepts values the parser rejects | `packages/zod/src/v4/core/to-json-schema.ts:500` |
| 2 | 🟡 DESIGN | Whether an intersection folds depends on how each target writes a reference | `packages/zod/src/v4/core/to-json-schema.ts:540` |
| 3 | 🟡 DESIGN | The fold changes the shared map in place, so a second `emit` no longer matches a fresh one | `packages/zod/src/v4/core/to-json-schema.ts:559` |
| 4 | 🟡 DESIGN | Two of the fold's guards have no test | `packages/zod/src/v4/core/to-json-schema.ts` |

---

### 🔴 1 · The shared-key merge pools nested objects that the parser keeps separate, so the schema accepts values the parser rejects

`packages/zod/src/v4/core/to-json-schema.ts:500` · Anyone validating against the emitted schema (OpenAPI, form validators, LLM structured output) accepts a payload that `parse` then rejects. Before this change, both rejected it.

When both members declare the same key, `foldObjects` calls itself on the two property schemas:

```ts
      const merged =
        parts.length === 1
          ? parts[0]!
          : (foldObjects(parts) ?? ({ allOf: parts as JSONSchema.BaseSchema[] } as JSONSchema.BaseSchema)); // ← top-level pooling rule applied one level down
```

The parser pools unrecognized keys only at the intersection's own top level. A nested `strictObject` reports its unknown keys at path `["x"]`, which this code never pools, so the parse fails. This is `handleIntersectionResults` at `packages/zod/src/v4/core/schemas.ts:2798`:

```ts
    if (iss.code === "unrecognized_keys" && !iss.path?.length) { // ← nested strictness is never pooled
```

In the run below, `s = z.object({ x: z.strictObject({ p: z.string() }) }).and(z.object({ x: z.object({ q: z.string().optional() }) }))`. The schema comes from `z.toJSONSchema(s, { io: "input" })` and is checked with ajv 8.20.0 against `{ x: { p: "a", zz: 1 } }`:

```console
# main
parser: false  schema: false
# this PR
x: {"type":"object","properties":{"p":{"type":"string"},"q":{"type":"string"}},"required":["p"]}
parser: false  schema: true
```

Two finders reproduced the same effect for strict & strict, strict & loose, and through union distribution. The PR's sweep missed it because it only checks that the schema accepts what the parser produces. It never checks that the schema rejects what the parser rejects.

> 🔧 **Fix:** the parser's pooling of key sets applies only at the intersection's own level. A key declared by both members keeps each nested member's closedness (the base `allOf` did). The existing shared-key test with plain `z.object` members must still produce one merged object, and there should be a test with a nested `strictObject` member that goes red against this commit.

---

### 🟡 2 · Whether an intersection folds depends on how each target writes a reference

`packages/zod/src/v4/core/to-json-schema.ts:540` · On draft-07, draft-04 and OpenAPI 3.0, a described use of a named intersection still emits the unsatisfiable `allOf`. On 2020-12 the same input folds. This contradicts "the output is identical on every target".

The fold checks the carrier only for object keywords, not for a reference. This is the guard in `foldIntersection`:

```ts
  for (const key of FOLDABLE_KEYS) if (key in json) return; // ← a sibling `$ref` on the carrier is not checked
```

On older targets, `flattenRef` writes the reference into the carrier's own `allOf` (`to-json-schema.ts:593`). That is the same array the fold uses as its handle, so the fold sees a `$ref` member and declines:

```ts
        schema.allOf.push(refSchema);
```

In this run, `I = z.object({a}).and(z.object({b})).meta({ id: "I" })` and the input is `z.object({ v: I.describe("d"), w: I })`. Here is `properties.v` on head:

```console
draft-2020-12 {"description":"d","$ref":"#/$defs/I","type":"object","properties":{"a":{"type":"string"},"b":{"type":"string"}},"required":["a","b"],"additionalProperties":false}
draft-07 {"allOf":[{"type":"object",...,"additionalProperties":false},{"type":"object",...,"additionalProperties":false},{"$ref":"#/definitions/I"}],"description":"d"}
```

On draft-07, `{a, b}` still fails validation while `parse` accepts it. On 2020-12 the result validates, but it repeats the `$defs` body inline next to the `$ref` that points to it.

> 🔧 **Fix:** the fold decides based on what the intersection is, not on how a target spelled its reference. A carrier that references a def gets the same answer on every target. A plain two-object intersection still folds on all of them.

---

### 🟡 3 · The fold changes the shared map in place, so a second `emit` no longer matches a fresh one

`packages/zod/src/v4/core/to-json-schema.ts:559` · `JSONSchemaGenerator` users who emit twice with different `reused` get an inlined copy where a fresh emit gives a `$ref`. This is the stale inline copy the description says the design avoids.

`foldIntersection` deletes the `allOf` from `seen.schema`/`seen.def`, which persist across emits:

```ts
  delete json.allOf;
  assignProps(json, folded);
```

The generator resets its pass guards on purpose so that a second `emit` with new params recomputes everything. A test pins this ("JSONSchemaGenerator re-runs shared passes when emit params change"). After the first emit, though, the member is no longer in the intersection's json, so `extractDefs` has nothing to point at. The run used `M = z.object({m})` and `root = z.object({ j: M.and(B), m2: M })`. On head, `emit(root)` followed by `emit(root, { reused: "ref" })` gave `"j":{"type":"object","properties":{"m":…,"b":…},…}`. A fresh generator gave `"j":{"allOf":[{"$ref":"#/$defs/__schema0"},…]}`. On main, the two outputs were byte-identical.

> 🔧 **Fix:** emitting must not alter the state that later emits read. A second `emit` with different params equals a fresh emit with those params, and the single-emit fold output stays unchanged.

---

### 🟡 4 · Two of the fold's guards have no test

`packages/zod/src/v4/core/to-json-schema.ts` changes, and no test reaches these cases. In a throwaway worktree, reverting each guard below left all 438 tests in the file passing:

| Case | Input | Expected |
|---|---|---|
| innermost-first fold order (reversing the loop over `ctx.intersections`) | `z.object({ k: z.object({a}).and(z.object({b})) }).and(z.object({ k: z.object({c}) }))` | `properties.k` is one object with `a`, `b`, `c`, `required: ["a","b","c"]`, and no `allOf` of closed objects |
| a union member carrying an annotation declines (the `Object.keys(union).length !== 1` guard) | `z.object({a}).and(z.union([z.object({v}), z.object({w: z.number()})]).describe("U"))` | the output keeps `allOf`, and `"U"` is still present |

> 🔧 **Fix:** each row gets a test that goes red with its guard reverted, and the existing intersection-folding tests keep passing.

---

Out of scope, but worth a look: a `__proto__` key folds to `allOf: [{type:"string"}, {}]`. `properties["__proto__"]` resolves through the prototype chain at `to-json-schema.ts:496`, so a catchall member's constraint on that key is dropped. No validation difference was observed.
