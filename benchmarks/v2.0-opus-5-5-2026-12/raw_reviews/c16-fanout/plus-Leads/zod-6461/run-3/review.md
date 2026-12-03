## 🟠 Ship after #1 and #2.

#1 and #2 must be fixed before merge. Both make the emitted schema newly wrong where the base output was right. #3 can follow later. #4 lists missing tests.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | The fold pools keys in places the parser does not, so schemas now accept values the parser rejects | `packages/zod/src/v4/core/to-json-schema.ts:500` |
| 2 | 🔴 BLOCKER | A property named `constructor` or `toString` emits `allOf: [..., null]` | `packages/zod/src/v4/core/to-json-schema.ts:496` |
| 3 | 🟡 DESIGN | The in-place fold makes `JSONSchemaGenerator.emit` output depend on earlier emits | `packages/zod/src/v4/core/to-json-schema.ts:675` |
| 4 | 🟡 DESIGN | Three decline paths have no test | `packages/zod/src/v4/core/to-json-schema.ts` |

---

### 🔴 1 · The fold pools keys in places the parser does not, so schemas now accept values the parser rejects

`packages/zod/src/v4/core/to-json-schema.ts:500` · Anyone who validates against the emitted schema (OpenAPI clients, form validators) now gets "valid" for payloads the server's `parse` rejects. In both shapes below, the base `allOf` agreed with the parser.

The parser's pooling rule in `handleIntersectionResults` at `packages/zod/src/v4/core/schemas.ts:2798` only applies to a root-level `unrecognized_keys` issue that comes directly from one side of the intersection:

```ts
    if (iss.code === "unrecognized_keys" && !iss.path?.length) {
      unrecIssue ??= iss;
```

`foldObjects` applies that same rule one level down when both members declare the same object key, at `packages/zod/src/v4/core/to-json-schema.ts:500`:

```ts
      const merged =
        parts.length === 1
          ? parts[0]!
          : (foldObjects(parts) ?? ({ allOf: parts as JSONSchema.BaseSchema[] } as JSONSchema.BaseSchema));
```

`foldIntersection` applies it again to every union branch at `packages/zod/src/v4/core/to-json-schema.ts:553`. A plain `z.union` of strict branches fails as `invalid_union` when more than one branch fails without aborting, and that issue is never pooled:

```ts
    const branches = (union[keyword] as JSONSchema._JSONSchema[]).map((branch) => foldObjects([...rest, branch]));
```

I ran two schemas in each tree:
- `s` is `z.object({ k: z.strictObject({ a: z.string() }) }).and(z.object({ k: z.strictObject({ b: z.string() }) }))`.
- `u` is `z.object({ name: z.string() }).and(z.union([z.strictObject({ v: z.string() }), z.strictObject({ c: z.number().optional() })]))`.

```ts
// main
s.safeParse({ k: { a: "x", b: "y" } }).success  // false
toJSONSchema(s)            // allOf of two members, each with k closed → rejects it too
u.safeParse({ name: "n", v: "s" }).success      // false
toJSONSchema(u)            // allOf[closed {name}, anyOf[...]] → rejects it too
// this PR
toJSONSchema(s).properties.k  // {"type":"object","properties":{"a":…,"b":…},"required":["a","b"],"additionalProperties":false} → accepts it
toJSONSchema(u).anyOf[0]      // {"type":"object","properties":{"name":…,"v":…},"required":["name","v"],"additionalProperties":false} → accepts it
```

The root cause is that strip and strict both emit `additionalProperties: false`. That is enough at the top level, where the parser pools, but nowhere else. The PR's sweep only checks that the schema accepts what the parser produces, so it cannot catch a schema that accepts too much.

> 🔧 **Fix:** fold a nested shared key, or distribute over a union, only where the parser actually pools the keys. Everywhere else, the output must stay at least as strict as the parser, for example by keeping the `allOf`. Top-level folds and discriminated-union distribution must keep producing what they produce today.

---

### 🔴 2 · A property named `constructor` or `toString` emits `allOf: [..., null]`

`packages/zod/src/v4/core/to-json-schema.ts:496` · Any intersection that has a property named after an `Object.prototype` member now produces an invalid JSON Schema document. `z.fromJSONSchema` crashes on it, and a sibling `catchall` stops applying to that key.

Line 492 already guards the write against prototype keys, but the read at `packages/zod/src/v4/core/to-json-schema.ts:496` does not:

```ts
        const part = other.properties?.[key] ?? undeclaredConstraint(other);
```

When a member does not declare `constructor`, this read returns the inherited `Object.prototype.constructor` function. The `??` fallback never runs, the function goes into `allOf`, and serialization turns it into `null`. Running `z.object({ constructor: z.string() }).and(z.object({ b: z.number() }))` in each tree printed:

```ts
// main
toJSONSchema(s)    // allOf of two objects; fromJSONSchema ok
// this PR
toJSONSchema(s).properties.constructor  // {"allOf":[{"type":"string"},null]}
fromJSONSchema(toJSONSchema(s))         // throws: Cannot read properties of null (reading 'not')
```

Pass 1 found the same result for `toString` and `valueOf`. `__proto__` emits `{}` instead of `null`.

> 🔧 **Fix:** every lookup into a member's `properties` reads own keys only, the same way the write at line 492 already does. The existing `__proto__` test must keep passing, and a member that does not declare the key must fall through to its catchall.

---

### 🟡 3 · The in-place fold makes `JSONSchemaGenerator.emit` output depend on earlier emits

`packages/zod/src/v4/core/to-json-schema.ts:675` · `emit` deliberately drops its guards so that each emit re-runs the passes against the current params. The fold breaks that: it deletes the `allOf` on the persistent `seen` entries, so a later emit cannot extract a member into a `$ref` any more.

The fold loop mutates the shared context at `packages/zod/src/v4/core/to-json-schema.ts:675`:

```ts
      for (const allOf of ctx.intersections) {
        for (const json of carriers.get(allOf) ?? []) foldIntersection(json);
      }
```

I used `r = z.object({ i: A.and(B), plain: A })`. Calling `emit(r)` and then `emit(r, { reused: "ref" })` gives an inline folded `i`. A fresh generator with the same params gives `i: {"allOf":[{"$ref":"#/$defs/__schema0"},…]}`. In base, the two outputs are identical. The class is deprecated and both outputs are valid schemas, so this does not block, but the same call no longer gives the same answer.

> 🔧 **Fix:** a second `emit` with the same params returns the same document as a fresh generator. The fold must not destroy state that a later `extractDefs` pass reads.

---

### 🟡 4 · Three decline paths have no test

`packages/zod/src/v4/core/to-json-schema.ts` adds several guards that make the fold stand down, and no test reaches these three:

| Case | Input | Expected |
|---|---|---|
| a union with its own annotation declines (line 551) | `z.object({ a: z.string() }).and(z.union([X, Y]).describe("U"))` | `allOf` has length 2 and `allOf[1].description === "U"` |
| a plain `z.record` member declines, as the description promises (only `looseRecord` with a regex key is tested) | `z.object({ a: z.number() }).and(z.record(z.string(), z.number()))` | `allOf` is kept on draft-2020-12 |
| an override that writes `required` or `properties` onto the intersection wins | an override setting `jsonSchema.required = ["z"]` | `allOf` is kept and `required` equals `["z"]` |

> 🔧 **Fix:** each row gets a test that fails when its guard is removed.

---

Out of scope, but worth a look: on draft-04 and OpenAPI 3.0 a record emits no `propertyNames`, so a `z.record` member does fold there. That contradicts the description's "identical on every target".

All scratch worktrees I created, including the two that pass 1 could not remove, have been removed. The repository is left with only its own worktree.
