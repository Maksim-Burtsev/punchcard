I found one real bug: the fold merges nested objects that share a key, but the parser only pools unknown keys at the top level. The emitted schema now accepts values the parser rejects. I ran small `tsx` scripts against the source to confirm the main cases, but did not run the project's test suite.

## Bug: nested objects under a shared key fold as if their keys were pooled

When both members declare the same key and both values are objects, `foldObjects` (`packages/zod/src/v4/core/to-json-schema.ts`, the `foldObjects(parts) ?? { allOf: parts }` branch) folds them into one object. The code comment calls this "the same intersection one level down". The parser doesn't work that way. `handleIntersectionResults` (`packages/zod/src/v4/core/schemas.ts:2798`) only pools `unrecognized_keys` issues that have an empty path (`!iss.path?.length`). An unknown-key error from a nested strict object has path `["x"]`, so it is reported as a normal failure.

Reproduced:

```ts
const s = z.object({ x: z.strictObject({ a: z.string() }) })
  .and(z.object({ x: z.strictObject({ b: z.string() }) }));

s.safeParse({ x: { a: "", b: "" } }).success; // false — and no value can pass
z.toJSONSchema(s);
// properties.x = { type:"object", properties:{a,b}, required:["a","b"], additionalProperties:false }
// → the schema accepts {x:{a:"",b:""}}
```

- **Before:** the `allOf` rejected everything, which matched the parser here because the parser also accepts nothing.
- **After:** the schema accepts values the parser rejects.
- **Input mode** (`io: "input"`) has the same result, because `z.strictObject` still emits `additionalProperties: false` there.
- **Mixed nesting** (strict object on one side, plain `z.object` on the other) has the same problem in output mode.

At the nested level, output mode gives `z.object` and `z.strictObject` the same schema (`additionalProperties: false`), but they behave differently. With `z.object` the nested fold is correct, since each side strips the other's keys and `mergeValues` puts them back together. With `z.strictObject` it is wrong. Since the fold can't tell them apart, it is only safe to pool unknown keys at the top level. At deeper levels, a shared object-valued key should either stay as `allOf: parts`, or fold only when no part is closed.

The description's "0 regressed" doesn't cover this. The sweep only checks that values the parser accepts are also accepted by the schema, so a schema that accepts too much can never count as a regression. A few fixtures that check rejection (for example, nested strict objects under a shared key) would catch it.

## Checked and fine
- Union distribution (`oneOf` from a discriminated union, `anyOf` from `z.union`, including strict branches): it matches the parser in what I tried.
- Members named with `.meta({ id })` stay as `$ref`. This includes draft-07, where an inherited `$ref` is pushed into the `allOf`, so the fold declines.
- `.describe()` on the intersection itself survives the fold.
- Intersections reached through `z.lazy` and reused ones are both folded.
- Conflicting types on the same key become `allOf: [string, number]`.
- A `catchall` is applied to the sibling's keys, and `additionalProperties` combines as the table in the description says.

## Nit
- **Timing test** (`to-json-schema.test.ts:2997`): `folded.elapsed < plain.elapsed * 4 + 100` compares a cold first run against a warmed-up second run inside one test. It can pass or fail depending on what the JIT does. Running a warm-up conversion first, or comparing the best of a few runs, would make it more stable.
