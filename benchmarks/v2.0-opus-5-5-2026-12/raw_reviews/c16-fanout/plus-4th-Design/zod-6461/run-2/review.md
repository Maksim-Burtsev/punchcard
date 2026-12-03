## 🟠 Ship after #1.

Finding #1 must be fixed before merge, because certain property names make the emitted document fail to compile. Findings #2–#5 are cases where the fold now disagrees with the parser or with its own stated rules; they should be closed in this PR or filed, and #6 lists the missing tests.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | A key named `constructor` or `toString` emits a schema ajv refuses to compile | `packages/zod/src/v4/core/to-json-schema.ts:494` |
| 2 | 🟡 DESIGN | Nested strict objects fold open where the parser rejects them | `packages/zod/src/v4/core/to-json-schema.ts:500` |
| 3 | 🟡 DESIGN | Distributing over a `oneOf` breaks its exactly-one rule in both directions | `packages/zod/src/v4/core/to-json-schema.ts:553` |
| 4 | 🟡 DESIGN | An `override`'s `anyOf`/`oneOf` on the intersection is silently replaced | `packages/zod/src/v4/core/to-json-schema.ts:540` |
| 5 | 🟡 DESIGN | A second `emit()` on the same generator inlines a member a fresh one keeps as `$ref` | `packages/zod/src/v4/core/to-json-schema.ts:663` |
| 6 | 🟡 DESIGN | Fold branches that no test pins | `packages/zod/src/v4/core/to-json-schema.ts` |

---

### 🔴 1 · A key named `constructor` or `toString` emits a schema ajv refuses to compile

`packages/zod/src/v4/core/to-json-schema.ts:494` · Anyone who intersects objects where only one side declares a key like `constructor`, `toString` or `valueOf` gets a JSON Schema document that ajv rejects outright. On main, the same document compiled.

The diff guards the output map with `hasOwnProperty` (line 492), but the lookup into each member's `properties` uses plain indexing. For a member that does not declare the key, that indexing returns the inherited `Object.prototype` function, not `undefined`:

```ts
      const parts: JSONSchema._JSONSchema[] = [];
      for (const other of objects) {
        const part = other.properties?.[key] ?? undeclaredConstraint(other); // ← `{b}.properties.toString` is Object.prototype.toString
        if (part === null || part === undefined) continue;
        if (!parts.some((seen) => JSON.stringify(seen) === JSON.stringify(part))) parts.push(part);
      }
      const merged =
        parts.length === 1
          ? parts[0]!
          : (foldObjects(parts) ?? ({ allOf: parts as JSONSchema.BaseSchema[] } as JSONSchema.BaseSchema)); // ← function lands in allOf
```

The function is serialized as `null`. Because `??` never falls through, the sibling's catchall is also never applied to that key. Both trees were run against ajv 8.20.0:

```pycon
# main
toString | parse: true | ajv: false
   {"allOf":[{"type":"object","properties":{"toString":{"type":"string"}},...},{"type":"object","properties":{"b":{"type":"number"}},...}]}
# this PR
toString | parse: true | ajv: COMPILE ERROR: schema is invalid: data/properties/toString/allOf/1 must be object,boolean
   {"toString":{"allOf":[{"type":"string"},null]},"b":{"type":"number"}}
```

> 🔧 **Fix:** a member contributes a schema for a key only when it declares that key as its own property; otherwise only its catchall applies. The `__proto__` case and the other cases that already fold must keep their current output.

---

### 🟡 2 · Nested strict objects fold open where the parser rejects them

`packages/zod/src/v4/core/to-json-schema.ts:500` · When both sides declare the same key holding strict objects, the emitted schema now accepts a value the parser always rejects. On main, the schema and the parser agreed.

The comment at line 493 calls the shared-key merge "the same intersection one level down", and line 503 calls `foldObjects` recursively, so the top-level pooling rule is applied at every depth. The parser pools unrecognized keys only at the root, in `handleIntersectionResults` at `packages/zod/src/v4/core/schemas.ts:2796`:

```ts
  const collect = (iss: errors.$ZodRawIssue, side: "l" | "r"): boolean => {
    let keys: string[];
    if (iss.code === "unrecognized_keys" && !iss.path?.length) { // ← root only; a nested strict object still rejects its sibling's keys
      unrecIssue ??= iss;
      keys = iss.keys as string[];
```

The input was `z.object({ k: z.strictObject({ x: z.number() }) }).and(z.object({ k: z.strictObject({ y: z.number() }) }))` with the value `{ k: { x: 1, y: 2 } }`:

```pycon
# main
nested-strict | parse: false | ajv: false
# this PR
nested-strict | parse: false | ajv: true
   {"k":{"type":"object","properties":{"x":{"type":"number"},"y":{"type":"number"}},"required":["x","y"],"additionalProperties":false}}
```

The underlying cause is that the fold rebuilds the parser's rule from emitted keywords. Strict and plain objects both emit `additionalProperties: false`, yet nested plain objects do merge in the parser. The PR's sweep only checks that values the parser accepts are also accepted by the schema, so it cannot detect this direction of error.

> 🔧 **Fix:** a nested shared key folds only when the parser would pool its keys; nested strict members keep their own closedness. The nested plain-object merge that works today must keep working.

---

### 🟡 3 · Distributing over a `oneOf` breaks its exactly-one rule in both directions

`packages/zod/src/v4/core/to-json-schema.ts:553` · For a `z.xor` whose branches were kept exclusive only by closedness, the folded `oneOf` now rejects values the parser accepts and accepts values it rejects. Rejecting valid values is the same class of bug this PR sets out to fix.

The union path rewrites `A & oneOf[X, Y]` as `oneOf[A⊕X, A⊕Y]`:

```ts
    const branches = (union[keyword] as JSONSchema._JSONSchema[]).map((branch) => foldObjects([...rest, branch]));
    if (branches.some((b) => !b)) return;
    folded = { [keyword]: branches } as JSONSchema.BaseSchema; // ← oneOf kept, but each branch is now a pooled merge, not a true intersection
```

That rewrite holds for `anyOf`. For `oneOf`, it needs each folded branch to match exactly what the original branch did, and the pooled merge widens the branches. A finder ran `z.strictObject({ a }).and(z.xor([z.strictObject({ k: z.string().optional() }), z.strictObject({ a })]))` on both trees with ajv. On main, schema and parser agreed: `{a:"1"}` accepted and `{a:"1",k:"x"}` rejected. With this PR, `{a:"1"}` is rejected because two branches match, and `{a:"1",k:"x"}` is accepted.

> 🔧 **Fix:** distribution emits `oneOf` only when the folded branches stay mutually exclusive, and otherwise declines or emits a keyword that does not require exclusivity. Discriminated unions with distinct discriminators must still fold.

---

### 🟡 4 · An `override`'s `anyOf`/`oneOf` on the intersection is silently replaced

`packages/zod/src/v4/core/to-json-schema.ts:540` · A user whose `override` adds an `anyOf` constraint to an intersection that also has a union member loses that constraint from the output. This contradicts the PR's own rule that "An `override` also wins".

The guard checks only the four object keywords, but the union path also writes `anyOf` or `oneOf` onto the same object:

```ts
  for (const key of FOLDABLE_KEYS) if (key in json) return; // ← anyOf/oneOf written by override is not checked
```

At line 560, `assignProps(json, folded)` then overwrites the override's array with the distributed branches. Two finders reproduced this independently. With an override adding `anyOf: [{ required: ["a"] }, { required: ["b"] }]`, main keeps the constraint next to `allOf`, and this PR drops it, so ajv accepts `{ k: "x" }`. The list of keys that are safe to overwrite is now written in one place (`FOLDABLE_KEYS`), while the keys actually overwritten come from two (`FOLDABLE_KEYS` and `UNION_KEYS`).

> 🔧 **Fix:** the fold declines whenever the intersection already holds any keyword the fold would write, union keywords included. The existing override test must keep passing.

---

### 🟡 5 · A second `emit()` on the same generator inlines a member a fresh one keeps as `$ref`

`packages/zod/src/v4/core/to-json-schema.ts:663` · Code that reuses a `JSONSchemaGenerator` and emits again with `reused: "ref"` gets an inlined copy of a member. A fresh generator would emit a `$ref` for it. That inlined copy is the "stale copy" the PR description says this design avoids.

`emit()` clears its guards so that every pass re-runs on the shared `seen` map, at `packages/zod/src/v4/core/json-schema-generator.ts:122`:

```ts
    this.ctx.sharedEmitDoneFor = undefined;

    extractDefs(this.ctx, schema);
    const result = finalize(this.ctx, schema);
```

The fold block, however, deletes `allOf` and rewrites `seen.schema`/`seen.def` in place on the first emit, so the second `extractDefs` no longer has a member to turn into a `$ref`. The probe used `M = z.object({ a })` and `S = z.object({ x: M.and(z.object({ b })), y: M })`. On this PR, `emit(S)` followed by `emit(S, { reused: "ref" })` gave `x` as the folded inline object with `y` as a `$ref`. A fresh generator given `{ reused: "ref" }` gave `x` as `allOf: [{ $ref }, {...}]`. On main, both sequences produced the same output.

> 🔧 **Fix:** for the same parameters, a repeated `emit()` produces the same document as a fresh generator. The single-emit and registry outputs must not change.

---

### 🟡 6 · Fold branches that no test pins

`packages/zod/src/v4/core/to-json-schema.ts` adds the following cases, and no test in the diff reaches them:

| Case | Input | Expected |
|---|---|---|
| a union member carrying its own keyword declines (line 551) | `z.object({ n: z.string() }).and(z.union([z.object({ v: z.string() }), z.object({ c: z.number() })]).describe("U"))` | output keeps `allOf` and `description: "U"`; with the line deleted, the description is dropped and the whole test file still passes |
| intersections fold innermost first (line 675) | a union branch that is itself an intersection, `z.object({ n }).and(z.union([z.object({ a }).and(z.object({ b })), z.object({ c })]))` | `anyOf` of merged `{n,a,b}` and `{n,c}`; with the loop reversed, the whole test file still passes |
| the linear-time guard catches a hoisted fold on a fast machine | the fold moved out of the `sharedEmitDoneFor` guard | the test goes red; the bound `plain * 4 + 100` was beaten by only 18% at a plain time of ~28 ms, and at the measured ~9× cost it stops tripping once the plain conversion takes under ~20 ms |
| the emitted schema rejects what the parser rejects | the inputs from #2 and #3 | ajv and `safeParse` agree in both directions; the 1456-fixture sweep in the description is not part of the diff, and no test uses ajv |

> 🔧 **Fix:** each row has a test that fails when the corresponding branch is removed or reordered, and the timing guard fails for a hoisted fold whatever the machine's speed.
