## 🟠 Ship after #1, #2, #3.

Findings #1–#3 are new disagreements between the emitted schema and the parser, and each must be fixed before merge. #4 and #5 are smaller gaps that can close in this PR, and #6 lists the missing tests.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | The nested fold pools keys the parser never pools, so the schema accepts values `parse` rejects | `packages/zod/src/v4/core/to-json-schema.ts:500` |
| 2 | 🔴 BLOCKER | Distributing over a `oneOf` makes branches overlap, so valid input is rejected | `packages/zod/src/v4/core/to-json-schema.ts:553` |
| 3 | 🔴 BLOCKER | A property named `constructor` or `toString` emits an invalid schema | `packages/zod/src/v4/core/to-json-schema.ts:496` |
| 4 | 🟡 DESIGN | An override that writes `anyOf`/`oneOf` onto the intersection is silently overwritten | `packages/zod/src/v4/core/to-json-schema.ts:540` |
| 5 | 🟡 DESIGN | "flatten simple intersections" no longer tests flattening | `packages/zod/src/v4/classic/tests/to-json-schema.test.ts:3601` |
| 6 | 🟡 DESIGN | Fold branches with no test | `packages/zod/src/v4/core/to-json-schema.ts` |

---

### 🔴 1 · The nested fold pools keys the parser never pools, so the schema accepts values `parse` rejects

`packages/zod/src/v4/core/to-json-schema.ts:500` · Anyone validating against the emitted schema (OpenAPI clients, form generators) now gets "valid" for payloads the server's `parse` throws on. Before this change, the schema rejected them correctly.

When both members declare the same key, `foldObjects` calls itself on the property-level parts at `to-json-schema.ts:500`. That pools the nested key sets and closes the nested object only when every side is closed:

```ts
      const merged =
        parts.length === 1
          ? parts[0]!
          : (foldObjects(parts) ?? ({ allOf: parts as JSONSchema.BaseSchema[] } as JSONSchema.BaseSchema));
```

The parser pools only at the top level. The intersection's issue collector at `packages/zod/src/v4/core/schemas.ts:2798` takes only path-less `unrecognized_keys`:

```ts
    if (iss.code === "unrecognized_keys" && !iss.path?.length) {
```

A strict object nested under a shared key still rejects the other side's nested keys. The probe used `z.looseObject({ n: z.strictObject({ q: z.string() }) }).and(z.looseObject({ n: z.strictObject({ p: z.string() }) }))` with the input `{ n: { p: "1", q: "2" } }`, checked with ajv 8.20.0:

```ts
// main
nested-both-strict {"n":{"p":"1","q":"2"}} parser= false ajv= false
// this PR
nested-both-strict {"n":{"p":"1","q":"2"}} parser= false ajv= true
```

The PR's 1456-fixture sweep could not catch this, because it only asserts that values the parser *accepts* are accepted by the schema.

> 🔧 **Fix:** the emitted schema rejects every value the parser rejects as well as accepting every value it accepts. Key pooling applies only at the intersection's own level; a shared key's sub-schemas keep their own closedness. The sweep should also assert the reject direction.

---

### 🔴 2 · Distributing over a `oneOf` makes branches overlap, so valid input is rejected

`packages/zod/src/v4/core/to-json-schema.ts:553` · A `z.xor` member combined with a base object now emits a schema that rejects input the parser accepts and that `main`'s schema accepted. This is a regression, not a remaining gap.

`foldIntersection` rewrites `A & oneOf[X, Y]` as `oneOf[A&X, A&Y]` at `to-json-schema.ts:553`:

```ts
    const branches = (union[keyword] as JSONSchema._JSONSchema[]).map((branch) => foldObjects([...rest, branch]));
    if (branches.some((b) => !b)) return;
    folded = { [keyword]: branches } as JSONSchema.BaseSchema;
```

The identity holds for `anyOf`. For `oneOf` it does not: folding opens a strict branch to the base's keys, so two branches that were exclusive can now both match. The probe used `z.looseObject({ a: z.string() }).and(z.xor([z.strictObject({ x: z.string() }), z.looseObject({})]))` with the input `{ a: "1", x: "s" }`:

```ts
// main
xor-oneOf {"a":"1","x":"s"} parser= true ajv= true
// this PR
xor-oneOf {"a":"1","x":"s"} parser= true ajv= false
```

The only `oneOf` the tests cover is a discriminated union, where the `const` keeps branches exclusive whatever the fold does.

> 🔧 **Fix:** a distributed `oneOf` stays exclusive exactly where the original was, or the fold declines. Distribution over `anyOf` and over discriminated unions keeps working.

---

### 🔴 3 · A property named `constructor` or `toString` emits an invalid schema

`packages/zod/src/v4/core/to-json-schema.ts:496` · Any intersection where only one member declares a key inherited from `Object.prototype` now emits a document ajv refuses to compile. On `main` it compiled.

The diff guards the *output* map against the prototype chain at line 492. The read of each member's `properties` at `to-json-schema.ts:496` has no such guard:

```ts
        const part = other.properties?.[key] ?? undeclaredConstraint(other);
```

For a member that does not declare `constructor`, this read returns `Object.prototype.constructor`, a function. The function goes into `parts` as a constraint, the fallback wraps it in an `allOf`, and `JSON.stringify` turns it into `null`. Because the read never comes back `undefined`, the `?? undeclaredConstraint(other)` fallback never runs, so the member's catchall is also skipped for that key. For `__proto__`, the leaked value is `{}`. The probe used `z.strictObject({ constructor: z.string() }).and(z.strictObject({ b: z.string() }))`:

```ts
// main
ajv compile: ok
// this PR
{"allOf":[{"type":"string"},null]}
ajv compile: schema is invalid: data/properties/constructor/allOf/1 must be object,boolean
```

> 🔧 **Fix:** a member's constraint on a key comes only from its own properties, never the prototype chain. `__proto__`, `constructor` and `toString` keys fold like any other key, and the existing `__proto__` own-property test keeps passing.

---

### 🟡 4 · An override that writes `anyOf`/`oneOf` onto the intersection is silently overwritten

`packages/zod/src/v4/core/to-json-schema.ts:540` · The PR description promises "an `override` also wins", but the guard only checks the keys the object fold writes, not the union keys the distributed fold writes.

The guard at `to-json-schema.ts:540` checks only the four object keywords:

```ts
  for (const key of FOLDABLE_KEYS) if (key in json) return;
```

The distribution path then writes `{ [keyword]: branches }` through `assignProps(json, folded)` at line 560. That replaces any `anyOf` or `oneOf` the override put on the intersection. In a pass-2 probe, an override that set `jsonSchema.anyOf = [{ required: ["zzz"] }]` on `z.object({a}).and(z.union([...]))` kept that constraint on `main` and lost it on this PR. The keys the guard protects and the keys the fold writes are maintained as two separate lists.

> 🔧 **Fix:** the fold declines whenever the intersection already carries any key it would write. An override that writes `additionalProperties` still wins, as it does today.

---

### 🟡 5 · "flatten simple intersections" no longer tests flattening

`packages/zod/src/v4/classic/tests/to-json-schema.test.ts:3601` · The rewritten snapshot only pins the folded object, which comes out the same whether or not `isSimpleIntersection` merged the nested `allOf`. The flattening path that still matters for members that cannot fold has lost its only test.

The test builds `FirstSchema.and(SecondSchema).and(ThirdSchema).describe("123")` and now snapshots a single object:

```ts
test("flatten simple intersections", () => {
```

In a throwaway worktree, a pass-2 run made `isSimpleIntersection` always return `false` and ran the whole file. This test still passed. The only failure was "more than one union member is left alone", and only because it happens to check an `allOf` of length 3.

> 🔧 **Fix:** some test goes red when nested intersection flattening is disabled, using members that cannot fold (e.g. string constraints or annotated objects). The folded-object snapshot stays.

---

### 🟡 6 · Fold branches with no test

These cases in `packages/zod/src/v4/core/to-json-schema.ts` are not reached by any test:

| Case | Input | Expected |
|---|---|---|
| a union that carries its own keys declines | `z.object({n}).and(z.union([z.object({v}), z.object({c})]).describe("U"))` | the `allOf` survives and `"description": "U"` is still on the union (removing the guard at line 551 turned no test red) |
| folding inside a non-root `$defs` entry | `I = A.and(B).meta({ id: "I" })`; `z.object({ x: I, y: I })` | `$defs.I` is the folded object; today only the root's `seen.def` path is asserted |
| the `__proto__` key's value | `z.object({ ["__proto__"]: z.string() }).and(z.object({ b: z.number() }))` | `properties.__proto__` equals `{ type: "string" }`; the existing test only checks it is an own property |
| an override's `type`/`properties`/`required` wins | an override that writes `properties` onto the intersection | the fold declines; only `additionalProperties` is exercised today |

> 🔧 **Fix:** each row has a test that goes red with that branch removed. The existing fold tests keep passing.

---

Out of scope, but worth a look: on draft-07, draft-04 and openapi-3.0, `flattenRef` pushes a `$ref` into the intersection's own `allOf`. So `A.and(B).meta({ id }).describe(...)` used as a property still emits two closed members that validate nothing. That is the bug this PR fixes on 2020-12, and the output is the same as on `main`.
