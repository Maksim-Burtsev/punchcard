## 🟡 Ship with care.

None of these blocks the merge. Fix #1 in this PR if you can, because it makes the emitted schema accept data the parser rejects, in cases where the old output agreed with the parser. #2 contradicts the description's promise that an `override` wins over the fold, and #3 is the test cases still missing.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The fold pools keys below the top level, where the parser does not, so the schema now accepts values the parser rejects | `packages/zod/src/v4/core/to-json-schema.ts:500` |
| 2 | 🟡 DESIGN | Distributing over a union overwrites an `anyOf`/`oneOf` that an override wrote | `packages/zod/src/v4/core/to-json-schema.ts:540` |
| 3 | 🟡 DESIGN | Several fold and decline paths have no test that goes red | `packages/zod/src/v4/classic/tests/to-json-schema.test.ts` |

---

### 🟡 1 · The fold pools keys below the top level, where the parser does not, so the schema now accepts values the parser rejects

`packages/zod/src/v4/core/to-json-schema.ts:500` · Anyone who validates with the emitted schema (a client, a gateway, an LLM structured-output contract) will accept payloads that `parse` then rejects.

The fold rebuilds the parser's key-pooling rule. It then applies that rule in two places where the parser does not: one level down on a shared key, and inside each branch of a distributed union. The parser's rule pools strict-object rejections only when the issue is at the top level, at `packages/zod/src/v4/core/schemas.ts:2798`:

```ts
    if (iss.code === "unrecognized_keys" && !iss.path?.length) {
```

The fold recurses into shared keys with that same pooling rule, at `to-json-schema.ts:500`:

```ts
      const merged =
        parts.length === 1
          ? parts[0]!
          : (foldObjects(parts) ?? ({ allOf: parts as JSONSchema.BaseSchema[] } as JSONSchema.BaseSchema)); // ← nested strict objects pooled into one closed object
```

The union distribution at `to-json-schema.ts:553` does the same thing. It folds `A` into each branch, so a strict branch now declares `A`'s keys, but in the parser that branch sees the whole value and rejects them:

```ts
    const branches = (union[keyword] as JSONSchema._JSONSchema[]).map((branch) => foldObjects([...rest, branch]));
```

I ran both inputs against base and head with ajv 8.20.0 (draft 2020-12). `nested` is `z.object({ n: z.strictObject({ p }) }).and(z.object({ n: z.strictObject({ q }) }))`, and `u` is `z.object({ k }).and(z.union([z.strictObject({ x }), z.strictObject({ y: optional })]))`:

```
# main
nested-strict | zod: false | ajv: false
union-strict {k,x} | zod: false | ajv: false
# this PR
nested-strict | zod: false | ajv: true
union-strict {k,x} | zod: false | ajv: true
```

The PR's 1456-fixture sweep only checks one direction ("every value the parser produces must be accepted"). That is why this direction did not show up: 0 regressions in the sweep says nothing about values the parser rejects.

> 🔧 **Fix:** pooling applies only where the parser pools, at the top level of the intersection. A strict object nested under a shared key, or a strict union branch, keeps rejecting keys it does not declare, and the top-level fold keeps its current output. The sweep should also assert that values the parser rejects are rejected by the schema.

---

### 🟡 2 · Distributing over a union overwrites an `anyOf`/`oneOf` that an override wrote

`packages/zod/src/v4/core/to-json-schema.ts:540` · A user whose `override` puts `anyOf` or `oneOf` on an intersection loses it without any error, although the description says "anything it wrote onto the intersection is deliberate and the fold stands down."

The guard only looks for the four object keywords, at `to-json-schema.ts:540`:

```ts
  for (const key of FOLDABLE_KEYS) if (key in json) return;
```

The union path then writes `{ [keyword]: branches }` over the intersection with `assignProps(json, folded)` at `to-json-schema.ts:560`. Any `anyOf` or `oneOf` already on the object is replaced. In the run, `ov` is `z.object({ k }).and(z.union([z.object({ x }), z.object({ y })]))`, and its override sets `jsonSchema.anyOf = [{ required: ["k"] }]` on `ov`:

```
# main
override: {"$schema":"https://json-schema.org/draft/2020-12/schema","allOf":[{…k…},{"anyOf":[{…x…},{…y…}]}],"anyOf":[{"required":["k"]}]}
# this PR
override: {"$schema":"https://json-schema.org/draft/2020-12/schema","anyOf":[{…k,x…},{…k,y…}]}
```

> 🔧 **Fix:** the fold declines whenever the intersection already holds any keyword the fold would write, including the union keyword it is about to emit. An override-free intersection still folds as it does now.

---

### 🟡 3 · Several fold and decline paths have no test that goes red

`packages/zod/src/v4/core/to-json-schema.ts` changes, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| a union member that carries its own annotation | `z.object({ n }).and(z.union([z.object({ v }), z.object({ w })]).describe("U"))` | `allOf` is kept and `description: "U"` stays on the union member |
| only some branches fold | `z.object({ a }).and(z.union([z.object({ v }), z.string()]))` | `allOf` is kept, nothing is partly distributed |
| an inner intersection that only folds because it is processed first | `z.object({ a }).and(z.lazy(() => z.object({ b }).and(z.object({ c }))))` | one object with `a`, `b`, `c` |
| a non-lazy wrapper that shares the `allOf` array | `z.object({ x: A.and(B).optional() })` | `x` is folded |
| input mode with a default on one member | `z.object({ a: z.string().default("d") }).and(z.object({ b: z.number() }))`, `io: "input"` | `required: ["b"]`, no `additionalProperties` |
| flattening of object members in a chained intersection | `A.and(B).and(C)`, where "flatten simple intersections" now goes through the fold | a test that still asserts what `isSimpleIntersection` produces, since the rewritten snapshot no longer exercises it |

> 🔧 **Fix:** each row gets a test that goes red when the behavior it names is reverted, and the existing intersection snapshots keep passing.

Out of scope, but worth a look: on draft-07, draft-04 and OpenAPI 3.0, `flattenRef` pushes a `$ref` into the intersection's shared `allOf`. So `A.and(B).meta({ id }).describe(…)` still emits the unsatisfiable `allOf` there, while 2020-12 folds it. On draft-04 and OpenAPI 3.0, an object `.and(z.record(...))` also folds instead of declining. Both go against "identical on every target".
