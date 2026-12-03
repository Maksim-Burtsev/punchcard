## 🟠 Ship after #1.

Fix #1 before merging. The top-level fold is correct, but the PR applies the same fold recursively to nested keys, and there the parser works differently. As a result, the emitted schema now accepts values that both the parser and the old schema rejected.

### 🔴 1 · A nested key shared by both members is folded as if the parser pooled its keys, but the parser does not

`packages/zod/src/v4/core/to-json-schema.ts:500` · Anyone who validates against the emitted schema can produce data that `parse` then rejects. Before this change, both the emitted schema and the parser rejected it.

When both members declare the same key, `foldObjects` calls itself on the two property schemas:

```ts
      const merged =
        parts.length === 1
          ? parts[0]!
          : (foldObjects(parts) ?? ({ allOf: parts as JSONSchema.BaseSchema[] } as JSONSchema.BaseSchema)); // ← nested objects get the top-level pooling rule
      assignProp(properties, key, merged);
```

The PR relies on the parser's key pooling. In `handleIntersectionResults` at `packages/zod/src/v4/core/schemas.ts:2798`, that pooling only applies to issues at the root path:

```ts
    if (iss.code === "unrecognized_keys" && !iss.path?.length) {
```

Below the root, each side parses the nested object on its own. A nested `strictObject` therefore rejects the other side's keys, and the intersection fails. The emitted JSON can't show this: strip and strict objects both come out as `additionalProperties: false`, so the fold can't tell them apart. The schema here is `z.object({ k: z.strictObject({ a: z.string() }) }).and(z.object({ k: z.object({ a: z.string(), b: z.string().optional() }) }))`, checked with ajv 8.20.0 in each tree:

```
# main
nested strict & strip-with-optional {"k":{"a":"x","b":"y"}} parser: false schema: false
# this PR
nested strict & strip-with-optional {"k":{"a":"x","b":"y"}} parser: false schema: true
```

The PR description says "0 regressed", but its sweep only checks one direction: every value the parser produces must be accepted. It never checks that the schema rejects what the parser rejects, so this regression couldn't show up in it. The only test for the nested fold (`to-json-schema.test.ts:4126`) uses strip objects on both sides.

> 🔧 **Fix:** A nested shared key may fold only when the folded schema rejects every value that either side's nested parse rejects. When a nested member is strict, keep the `allOf`. The strip-and-strip nested fold and all top-level folds must keep working. Add a test that checks the rejecting direction for a nested `strictObject`.
