## 🟠 Ship after #1, #2.

The fix works for flat top-level intersections. But in two places it applies the parser's "pool the key sets" rule where the parser doesn't pool. There the emitted schema now accepts values Zod rejects, which the base commit did not do. Fix #1 and #2 before merge; #3 can follow.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | A key both members declare as a strict object now accepts nested data Zod rejects | `packages/zod/src/v4/core/to-json-schema.ts:500` |
| 2 | 🔴 BLOCKER | Distributing over a union of strict branches accepts what the union rejects | `packages/zod/src/v4/core/to-json-schema.ts:553` |
| 3 | 🟡 DESIGN | The fold's decline and carrier paths have no test, and no test checks the schema against the parser | `packages/zod/src/v4/core/to-json-schema.ts` |

---

### 🔴 1 · A key both members declare as a strict object now accepts nested data Zod rejects

`packages/zod/src/v4/core/to-json-schema.ts:500` · Anyone validating with the emitted schema (OpenAPI request validation, LLM structured output) accepts nested objects that `parse` then throws on.

When both members declare the same key, `foldObjects` folds the two sub-schemas recursively with the same top-level rule:

```ts
      const merged =
        parts.length === 1
          ? parts[0]!
          : (foldObjects(parts) ?? ({ allOf: parts as JSONSchema.BaseSchema[] } as JSONSchema.BaseSchema));
```

Inside that recursion, the result is closed only when every member is closed (`to-json-schema.ts:512`). So a nested key that one strict member rejects is accepted as long as the other member declares it. The parser pools rejected keys only at the root, not at nested paths. Here is `handleIntersectionResults` at `packages/zod/src/v4/core/schemas.ts:2797`:

```ts
  const collect = (iss: errors.$ZodRawIssue, side: "l" | "r"): boolean => {
    let keys: string[];
    if (iss.code === "unrecognized_keys" && !iss.path?.length) { // ← root only; a nested unrecognized key always fails
```

For `z.object({ n: z.strictObject({ x: z.string() }) }).and(z.object({ n: z.strictObject({ y: z.string() }) }))` and the value `{ n: { x: "", y: "" } }`, checked with ajv 8.20.0:

```text
== base
nested-strict parser=false ajv=false
nested-strip  parser=true ajv=false
== head
nested-strict parser=false ajv=true
nested-strip  parser=true ajv=true
```

The cause is that the fold reads closedness off the emitted JSON. There, a strict object and a plain (stripping) object in output mode both emit `additionalProperties: false`. At the root the parser treats them the same, but one level down it does not, and the JSON no longer says which is which. The PR's 1,456-fixture sweep only asserts that values the parser accepts are accepted, so it cannot see a schema that is looser than the parser.

> 🔧 **Fix:** the fold never emits a schema that accepts a value the parser rejects; when a shared key's sub-schemas are objects, they must keep their own closedness unless the fold can tell that the member strips rather than rejects. Plain nested objects in output mode must still be accepted.

---

### 🔴 2 · Distributing over a union of strict branches accepts what the union rejects

`packages/zod/src/v4/core/to-json-schema.ts:553` · A base object combined with a `z.xor` or `z.union` of strict objects now emits branches that accept the base's keys, which the parser's union never lets through.

`foldIntersection` merges the base into each union branch and pools their key sets as if each branch were a direct member of the intersection:

```ts
    const branches = (union[keyword] as JSONSchema._JSONSchema[]).map((branch) => foldObjects([...rest, branch]));
```

The parser does not hand a branch's unrecognized keys up to the intersection. `z.xor` fails with `invalid_union` when no branch is clean, at `handleExclusiveUnionResults` in `packages/zod/src/v4/core/schemas.ts:2446`. `z.union` passes them up only when exactly one branch survives. For `z.object({ name: z.string() }).and(z.xor([z.strictObject({ email: z.string() }), z.strictObject({ phone: z.string() })]))` and `{ name: "", email: "" }`:

```text
== base
xor-strict    parser=false ajv=false
== head
xor-strict    parser=false ajv=true
```

The same distribution also breaks in the other direction. Pass 2 ran `z.object({ a }).and(z.xor([z.strictObject({ k }), z.object({ k, a })]))`: two branches folded into identical `oneOf` arms, so `oneOf` rejected `{ a: "", k: "" }`, which the parser accepts. Pass 2 also reproduced the accept case with `z.union` of strict branches whose keys are all optional. The new "distributes over a union" test only uses plain objects, so none of these cases are covered. Discriminated unions are not affected: the per-branch `const` keeps the arms exclusive, and they matched the parser.

> 🔧 **Fix:** distributing over a union only emits branches that accept exactly what the parser's union accepts for that branch, and keeps `oneOf` arms mutually exclusive. Otherwise it declines and keeps the `allOf`. A discriminated union of plain objects must still fold.

---

### 🟡 3 · The fold's decline and carrier paths have no test, and no test checks the schema against the parser

`packages/zod/src/v4/core/to-json-schema.ts` changes, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| a union member that carries its own keyword declines | `z.object({ n: z.string() }).and(z.union([...]).describe("U"))` | output keeps `allOf`, and the description stays on the union member |
| a wrapper that shares the intersection's `allOf` folds too | `A.and(B).default({...})` and `A.and(B).readonly()` | folded object that keeps `default` / `readOnly` |
| the emitted schema agrees with the parser | a few representative fixtures from the PR's sweep, run through ajv | ajv's accept/reject matches `safeParse` both ways, not only for values the parser accepts |

> 🔧 **Fix:** each row has a test that goes red with the fold reverted or broken; the existing snapshot tests keep passing.

Out of scope, but worth a look: on draft-07 and OpenAPI 3.0, an intersection with `.meta({ id })` that is re-annotated (`I.describe("d")`) still gets `{ $ref }` pushed into its `allOf` by `flattenRef`. That member stays unsatisfiable on those targets, as it was before this change.

The two blockers were re-run in both trees; the third pass of `__proto__` handling was dropped after checking that the extra `{}` it produces is an ordinary empty object and harmless. The scratch worktrees were removed, and your checkout's worktree list and status are unchanged.
