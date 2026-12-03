## 🟠 Ship after #1.

Fix #1 before merging. In two shapes, the new fold emits a schema that accepts values the parser rejects. #2 and #3 can land here or in a follow-up.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | The fold opens up keys in places where the parser doesn't, so the emitted schema now accepts values the parser rejects | `packages/zod/src/v4/core/to-json-schema.ts:500` |
| 2 | 🟡 DESIGN | The fold changes the generator's stored state, so a second `emit()` returns output from the first emit's settings | `packages/zod/src/v4/core/to-json-schema.ts:559` |
| 3 | 🟡 DESIGN | Three decline and input-mode paths have no test | `packages/zod/src/v4/core/to-json-schema.ts` |

---

### 🔴 1 · The fold opens up keys in places where the parser doesn't, so the emitted schema now accepts values the parser rejects

`packages/zod/src/v4/core/to-json-schema.ts:500` · Anyone validating with the emitted schema (an API gateway, an OpenAPI validator, structured LLM output) now accepts payloads that `schema.parse` throws on. On base the schema rejected these same payloads.

The parser lets a key through only if one side of the intersection accepts it, and it applies that rule in one place: unrecognized keys at the root of the intersection's two direct sides. `handleIntersectionResults` at `packages/zod/src/v4/core/schemas.ts:2798`:

```ts
if (iss.code === "unrecognized_keys" && !iss.path?.length) {   // ← root level only; a nested strict object's issue is never pooled
```

`foldObjects` applies the same rule again one level down. When both members declare a key, it folds their schemas together recursively, and the result is closed over the union of both sides' keys (`packages/zod/src/v4/core/to-json-schema.ts:500`):

```ts
      const merged =
        parts.length === 1
          ? parts[0]!
          : (foldObjects(parts) ?? ({ allOf: parts as JSONSchema.BaseSchema[] } as JSONSchema.BaseSchema));   // ← pools nested keys the parser keeps apart
```

Union distribution does the same thing across a `z.xor`. The xor checks each branch against the whole raw input, so a strict branch rejects the base's keys with `invalid_union`, and the parser never pools that issue. The fold, however, copies the base's properties into every branch (`packages/zod/src/v4/core/to-json-schema.ts:552`):

```ts
    const rest = allOf.filter((m) => m !== union);
    const branches = (union[keyword] as JSONSchema._JSONSchema[]).map((branch) => foldObjects([...rest, branch]));   // ← base keys become legal inside a closed xor branch
```

I ran both cases against base and head and validated with ajv 8.20.0. The first is `z.object({ k: z.strictObject({ a }) }).and(z.object({ k: z.strictObject({ b }) }))` with `{ k: { a: "x", b: "y" } }`. The second is `z.object({ n }).and(z.xor([z.strictObject({ a }), z.strictObject({ b })]))` with `{ n: "x", a: "1" }`:

```pycon
# main   nested: parser accepts: false  schema accepts: false
# main   xor:    parser accepts: false  schema accepts: false
# this PR nested: parser accepts: false  schema accepts: true
# this PR xor:    parser accepts: false  schema accepts: true
```

The PR's sweep only checks one direction: every value the parser produces must be accepted by the schema. False-accepts never reach it, so "0 regressed" doesn't cover them. These also aren't part of the 96 catchall/default leftovers the description lists.

> 🔧 **Fix:** fold only where the parser actually pools keys, which is the intersection's direct object sides and the union shapes the parser accepts through. A nested shared key and an exclusive (`z.xor`) union must keep the strictness each side has on its own. The plain-object nested case and the discriminated-union distribution must keep folding.

---

### 🟡 2 · The fold changes the generator's stored state, so a second `emit()` returns output from the first emit's settings

`packages/zod/src/v4/core/to-json-schema.ts:559` · `JSONSchemaGenerator` users who emit the same processed schema twice with different `reused`/`cycles` now get output that depends on what they emitted earlier.

`foldIntersection` rewrites the stored `ctx.seen` entry in place, so the original `allOf` is gone after the first finalize (`packages/zod/src/v4/core/to-json-schema.ts:559`):

```ts
  delete json.allOf;           // ← the intersection's original shape is destroyed in shared state
  assignProps(json, folded);
```

The generator resets its guards on every emit specifically so the whole-map passes can be run again (`packages/zod/src/v4/core/json-schema-generator.ts:120`). The test "JSONSchemaGenerator re-runs shared passes when emit params change" pins that contract:

```ts
    // extractDefs/finalize skip their whole-map passes when they have already run for this `external`, but they also branch on `cycles`, `reused`, `seen.count` and the metadata registry — any of which can change between emits, including with no params at all. Drop the guards so the passes re-run. ...
    this.ctx.sharedDefsExtractedFor = undefined;
    this.ctx.sharedEmitDoneFor = undefined;
```

I ran `S = z.object({ p: M.and(z.object({ y })), q: M })` through `gen.process(S); gen.emit(S, { reused: "inline" }); gen.emit(S, { reused: "ref" })` and compared it with a fresh generator emitting `{ reused: "ref" }`:

```pycon
# main    second: {"allOf":[{"$ref":"#/$defs/__schema0"},{"type":"object","properties":{"y":...}}]}
# main    fresh : {"allOf":[{"$ref":"#/$defs/__schema0"},{"type":"object","properties":{"y":...}}]}
# this PR second: {"type":"object","properties":{"x":{"type":"string"},"y":{"type":"number"}},...}
# this PR fresh : {"allOf":[{"$ref":"#/$defs/__schema0"},{"type":"object","properties":{"y":...}}]}
```

On the second emit, the member that `reused: "ref"` should extract stays inlined as a copy. The description says the fold avoids exactly that kind of stale inlined copy.

> 🔧 **Fix:** running emit again on a processed generator must give the same output as a fresh generator with the same params, with intersections included. The existing re-emit tests must keep passing, and a re-emit case with a reused intersection member should be added.

---

### 🟡 3 · Three decline and input-mode paths have no test

`packages/zod/src/v4/core/to-json-schema.ts` changes, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| a union member that carries its own keys declines | `z.object({ a: z.string() }).and(z.union([z.object({ v: z.string() }), z.object({ w: z.string() })]).describe("U"))` | `allOf` is kept and the union member still carries `description: "U"` |
| a `z.record()` member declines (the description's own example) | `z.object({ a: z.number() }).and(z.record(z.string(), z.number()))` on draft-2020-12 | the emitted `allOf` is unchanged from today |
| input mode with a strict member | `z.strictObject({ a: z.string() }).and(z.object({ b: z.number() }))`, `io: "input"` | the fold has no `additionalProperties: false`, because the plain side is open on input |

> 🔧 **Fix:** each row needs a test that goes red when its branch is reverted. The existing fold snapshots must keep passing.
