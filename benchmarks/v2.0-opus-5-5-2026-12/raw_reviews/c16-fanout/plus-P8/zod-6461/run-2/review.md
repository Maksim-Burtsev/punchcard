## 🟠 Ship after #1.

Finding #1 must be fixed before merge. The fold pools keys inside nested objects, which the parser never does, so the emitted schema now accepts values that both `main` and the parser reject. #2 and #3 can follow in a later change.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Nested strict objects lose their closedness, so the schema accepts values the parser rejects | `packages/zod/src/v4/core/to-json-schema.ts:500` |
| 2 | 🟡 DESIGN | The "0 regressed" sweep only measures acceptance, and the union distribution over-accepts where it can't see | `packages/zod/src/v4/core/to-json-schema.ts:553` |
| 3 | 🟡 DESIGN | Fold ordering and the union-annotation decline have no test | `packages/zod/src/v4/core/to-json-schema.ts` |

---

### 🔴 1 · Nested strict objects lose their closedness, so the schema accepts values the parser rejects

`packages/zod/src/v4/core/to-json-schema.ts:500` · Anyone validating with the emitted schema now accepts nested keys that zod rejects. On `main` the two agreed for these inputs.

When two members declare the same key, `foldObjects` folds that key's sub-schemas with the same pooling rule it uses at the top level:

```ts
      const merged =
        parts.length === 1
          ? parts[0]!
          : (foldObjects(parts) ?? ({ allOf: parts as JSONSchema.BaseSchema[] } as JSONSchema.BaseSchema));
```

The parser pools rejected keys only at the intersection's own level. `handleIntersectionResults` collects an `unrecognized_keys` issue only when its path is empty, at `packages/zod/src/v4/core/schemas.ts:2798`:

```ts
    if (iss.code === "unrecognized_keys" && !iss.path?.length) {
```

A strict object at `x` that rejects `q` produces an issue with path `["x"]`. That issue is never pooled, so the parser rejects the value. The fold instead merges `x` into one object, and that object is closed only if every side is closed. One strict side next to a plain `z.object` comes out open in `io: "input"`. In output mode the strict side's own keys are pooled in. I ran this schema against both trees, with ajv 8.20.0 on the emitted input schema:

```ts
const s = z.object({ x: z.strictObject({ p: z.string().optional() }) }).and(z.object({ x: z.object({ q: z.string().optional() }) }));
// value { x: { q: "a" } }
// main:    zod: false  ajv: false
// this PR: zod: false  ajv: true
```

Output mode shows the same regression. With `z.object({ n: z.strictObject({ x }) }).and(z.object({ n: z.looseObject({ y }) }))`, the value `{ n: { x: "1", y: "2" } }` gives zod false, `main` ajv false, and this PR's ajv true.

> 🔧 **Fix:** pool keys only at the intersection's own level, which is the only level the parser pools. A key that both members declare must keep each side's own closedness, and the existing case "a key both members declare has to satisfy both" must keep passing for plain nested objects.

---

### 🟡 2 · The "0 regressed" sweep only measures acceptance, and the union distribution over-accepts where it can't see

`packages/zod/src/v4/core/to-json-schema.ts:553` · The PR's evidence can't detect a schema that accepts too much. The union distribution has exactly that problem for strict union options.

The description says the sweep checks that "every value the parser produces must be accepted by the emitted schema". That catches over-rejection, which is the bug being fixed. It is blind to the opposite failure, which is the kind the fold introduces. Finding #1 is one instance. The union distribution is another. It folds the base's keys into every branch:

```ts
    const branches = (union[keyword] as JSONSchema._JSONSchema[]).map((branch) => foldObjects([...rest, branch]));
```

A strict `z.union` option rejects the base's keys on its own. When every option fails that way, the parser reports `invalid_union`, which is never pooled. I ran `z.strictObject({ a: z.string() }).and(z.union([z.strictObject({ x: z.string().optional() }), z.strictObject({ y: z.string().optional() })]))` against both trees:

```ts
// value { a: "1", x: "2" }
// main:    zod: false  ajv: false
// this PR: zod: false  ajv: true
```

The same shape with required `x`/`y` improves (zod true; `main` false, this PR true). Discriminated unions agree with the parser. So the distribution helps some union shapes and breaks others, and the sweep can only count the ones it helped. The Pass 2 finder also saw the same over-acceptance with `z.xor` of strict branches.

> 🔧 **Fix:** the sweep also asserts rejection: every value the parser rejects with a key error must be rejected by the emitted schema. The distribution then applies only to union shapes whose pooling the parser actually performs, and the discriminated-union and plain-object cases must still fold.

---

### 🟡 3 · Fold ordering and the union-annotation decline have no test

`packages/zod/src/v4/core/to-json-schema.ts` adds two behaviors that no test exercises. A finder changed each one in a throwaway worktree and re-ran the intersection tests. Both runs passed (81 passed):

| Case | Input | Expected |
|---|---|---|
| inner intersections fold before outer ones (the `ctx.intersections` loop order) | `z.object({ k: z.object({ a }).and(z.object({ b })) }).and(z.object({ k: z.object({ c }) }))` | `k` is one closed object with `a`, `b` and `c`. With the loop reversed, `k` becomes an `allOf` of two closed objects that accepts nothing, and no test fails. |
| a union member carrying an annotation declines (`Object.keys(union).length !== 1`) | `z.object({ a }).and(z.union([z.object({ v }), z.object({ w })]).describe("U"))` | The `allOf` is kept along with `description: "U"`. With the check deleted, the description is silently dropped and no test fails. |

> 🔧 **Fix:** each row needs a test that fails when its branch is reverted, and the existing intersection snapshots must keep passing.

Out of scope, but worth a look: in `foldObjects`, `other.properties?.[key]` goes through the prototype chain when the key is `__proto__`. It returns `Object.prototype`, which emits a stray `{}` member and skips that member's catchall for the key. The new `__proto__` test only checks that the key is an own property, not its value.
