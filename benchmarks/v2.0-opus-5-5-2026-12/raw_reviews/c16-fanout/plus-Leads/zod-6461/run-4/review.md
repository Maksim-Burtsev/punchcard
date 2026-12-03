## 🟠 Ship after #1, #2.

Findings #1 and #2 are new wrong behavior and must be fixed before merge. In #1 the emitted schema accepts values the parser rejects. In #2, a property named `constructor` produces a schema that ajv will not compile. #3 and #4 are worth closing in this PR, and #5 lists the missing tests.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | The fold merges unknown-key rules in places where the parser does not, so the schema now accepts values the parser rejects | `packages/zod/src/v4/core/to-json-schema.ts:500` |
| 2 | 🔴 BLOCKER | A property named `constructor` or `toString` produces a schema ajv refuses to compile | `packages/zod/src/v4/core/to-json-schema.ts:496` |
| 3 | 🟡 DESIGN | The override guard does not cover `anyOf`/`oneOf`, so an override's union is silently overwritten | `packages/zod/src/v4/core/to-json-schema.ts:539` |
| 4 | 🟡 DESIGN | The timing guard's fixed `+100` stops catching the hoist on faster machines | `packages/zod/src/v4/classic/tests/to-json-schema.test.ts:2994` |
| 5 | 🟡 DESIGN | The decline and identity paths of the fold have no test | `packages/zod/src/v4/core/to-json-schema.ts` |

---

### 🔴 1 · The fold merges unknown-key rules in places where the parser does not, so the schema now accepts values the parser rejects

`packages/zod/src/v4/core/to-json-schema.ts:500` · Anyone who validates against the emitted schema now accepts payloads that `schema.parse` then rejects. That covers API docs, gateways, and LLM structured output.

The PR copies one rule from the parser: a key is unrecognized only when every side rejects it. But the parser applies that rule only at the intersection's own level. `handleIntersectionResults` at `packages/zod/src/v4/core/schemas.ts:2798` merges an `unrecognized_keys` issue only when it has no path:

```ts
    if (iss.code === "unrecognized_keys" && !iss.path?.length) {
```

The fold applies the same merge again for every key that both members declare, at `foldObjects` in `packages/zod/src/v4/core/to-json-schema.ts:500`:

```ts
      const merged =
        parts.length === 1
          ? parts[0]!
          : (foldObjects(parts) ?? ({ allOf: parts as JSONSchema.BaseSchema[] } as JSONSchema.BaseSchema));
```

It does the same when it spreads the other member into each branch of an exclusive union (`z.xor` → `oneOf`) at line 553. The parser checks each `xor` option against the whole input and wraps the failures in `invalid_union`, so they are never merged.

I ran both trees with ajv 8.20.0 (draft 2020-12). The first input is `s = z.object({ n: z.strictObject({ x: z.string().optional() }) }).and(z.object({ n: z.strictObject({ y: z.string().optional() }) }))`. The second is `z.object({ a: z.string() }).and(z.xor([z.strictObject({ x: z.string() }), z.strictObject({ y: z.string() })]))`, checked against `{a:"1",x:"1"}`:

```text
# main
{"n":{"x":"1"}} parser: false ajv: false
xor             parser: false ajv: false
# this PR
{"n":{"x":"1"}} parser: false ajv: true
xor             parser: false ajv: true
```

The PR's 1,456-fixture sweep only asserted that values the parser accepts pass the schema. It never checked the reverse, so this direction shows up as "0 regressed".

> 🔧 **Fix:** merge unknown-key rules only where the parser does, which is the intersection's own top-level keys. A shared nested key and the branches of an exclusive union must keep each side's closedness separate. Add a test that checks the parser-rejected direction for both inputs. The current top-level folds must still produce the same output.

---

### 🔴 2 · A property named `constructor` or `toString` produces a schema ajv refuses to compile

`packages/zod/src/v4/core/to-json-schema.ts:496` · Any intersection whose object members declare a key that also exists on `Object.prototype` now emits a schema validators reject outright. Before this change the same schema compiled.

The fold guards its write against the prototype chain at line 492. The read four lines later goes through the prototype chain anyway. This is in `foldObjects` at `packages/zod/src/v4/core/to-json-schema.ts:496`:

```ts
        const part = other.properties?.[key] ?? undeclaredConstraint(other);
```

For a member that does not declare `constructor`, that lookup returns `Object`. `JSON.stringify` then turns it into `null` inside the emitted `allOf`. For `__proto__` it returns `Object.prototype`, which becomes `{}` (harmless, but wrong). For `s = z.object({ constructor: z.string() }).and(z.object({ b: z.number() }))`, with ajv 8.20.0:

```text
# main
emitted: {"allOf":[{...constructor...},{...b...}]}           ajv: false
# this PR
emitted: {"properties":{"constructor":{"allOf":[{"type":"string"},null]},...}}
ajv: compile error: schema is invalid: data/properties/constructor/allOf/1 must ...
```

The new `__proto__` test checks only `hasOwnProperty` and `required`. It never checks the property's value, so it misses this.

> 🔧 **Fix:** a member counts as constraining a key only if the key is an own property of that member's `properties`. The `__proto__` case must still fold with only the declared member's schema.

---

### 🟡 3 · The override guard does not cover `anyOf`/`oneOf`, so an override's union is silently overwritten

`packages/zod/src/v4/core/to-json-schema.ts:539` · An `override` that writes `anyOf` onto an intersection loses its output whenever the intersection spreads over a union. The PR says "an override also wins". Before this change the override's value was kept.

The guard in `foldIntersection` at `packages/zod/src/v4/core/to-json-schema.ts:539` checks only the four object keywords:

```ts
  for (const key of FOLDABLE_KEYS) if (key in json) return;
```

The union branch then writes `{ [keyword]: branches }` with `assignProps` at line 555, so it can overwrite a keyword the guard never checked. The input was `z.object({ a }).and(z.union([z.object({ v }), z.object({ w })]))` with an override that sets `anyOf = [{ title: "mine" }]`. On main the output keeps `[{"title":"mine"}]`. On this PR it becomes `[{"type":"object","properties":{"a":…,"v":…}…]`. The list of keywords the fold may overwrite now lives in two places, `FOLDABLE_KEYS` and `UNION_KEYS`, and the guard reads only one of them.

> 🔧 **Fix:** the fold declines whenever the intersection already has any keyword the fold would write, including `anyOf`/`oneOf`. The existing override tests must keep passing.

---

### 🟡 4 · The timing guard's fixed `+100` stops catching the hoist on faster machines

`packages/zod/src/v4/classic/tests/to-json-schema.test.ts:2994` · The guard that the PR says "fails when it is [hoisted]" only fails by a small margin, and the margin shrinks as the machine gets faster.

The new assertion is in "large registry converts in linear time" at `packages/zod/src/v4/classic/tests/to-json-schema.test.ts:2994`:

```ts
  // The intersection fold walks the whole map as well, so it has to run inside the same guard. Hoisting it back out costs ~10x at this size. Comparing the two conversions rather than asserting a fixed budget keeps this independent of how fast the machine is.
  const folded = convert(true);
  expect(folded.schemas.Inter).toMatchObject({ type: "object", properties: { a: {}, b: {} } });
  expect(folded.elapsed).toBeLessThan(plain.elapsed * 4 + 100);
```

Two separate review passes moved the fold out of its guard and ran the test body. The plain conversion took about 18–27 ms, so the bound came to about 173–209 ms. The hoisted fold took about 222–265 ms. It failed, but only by about 1.2–1.3×. The fixed `+100` dominates the bound, so on a machine roughly 1.5× faster the hoisted time drops under it and the regression passes. That contradicts the comment's claim that the check does not depend on machine speed.

> 🔧 **Fix:** the bound must scale with the plain run alone, with no fixed term that dominates it. The unhoisted fold must still pass comfortably.

---

### 🟡 5 · The decline and identity paths of the fold have no test

`packages/zod/src/v4/core/to-json-schema.ts` and the snapshot edits in `to-json-schema.test.ts` change behavior, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| A union that carries its own annotation declines | `z.object({ a }).and(z.union([z.object({ v }), z.object({ w })]).describe("U"))` | the output keeps `allOf` with `description: "U"`. With the `Object.keys(union).length !== 1` check removed, the fold spreads the union and drops `"U"`, and every test in the diff still passes |
| An intersection reached directly before its `z.lazy` wrapper | `const ch = A.and(B); z.object({ y: ch, x: z.lazy(() => ch) })` | both `x` and `y` are folded. Folding only the first carrier per array is not caught by the current lazy test |
| Simple-intersection flattening when the fold declines | `A.describe("a").and(B).and(C)` | a three-member `allOf`. After the snapshot edit, "flatten simple intersections" produces the same output whether or not `isSimpleIntersection` flattens |

> 🔧 **Fix:** each row needs a test that goes red with the corresponding piece reverted. The fold tests already in the diff must keep passing.

Out of scope: two things here predate this change and it does not make them worse. First, a nested member that is a `$ref` to a closed object still gives an `allOf` that matches nothing one level down. Second, on draft-07, `A.and(B).meta({ id }).describe()` keeps the unsatisfiable `allOf`, because `flattenRef` pushes a `$ref` into the shared array, while 2020-12 folds it. That contradicts the PR's claim that "the output is identical on every target".
