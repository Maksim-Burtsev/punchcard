6 findings (3 🔴 Important, 3 🟡 Nit):

1. 🔴 Important `packages/zod/src/v4/core/to-json-schema.ts:504`: When both members declare the same key as an object, the generated schema accepts data that the parser rejects. `foldObjects` recurses into the key's declarations and pools their keys, but `handleIntersectionResults` only pools `unrecognized_keys` issues at the top level (`!iss.path?.length`). A nested strict object rejecting a sibling's key therefore still fails the parse. Fix: only fold nested declarations when no member is closed (`additionalProperties: false`), or keep the nested `allOf` in that case.

   Failure scenario: `z.object({ k: z.strictObject({ a: z.string() }) }).and(z.object({ k: z.strictObject({ b: z.string() }) }))` now emits `k: { type: object, properties: {a, b}, required: [a, b], additionalProperties: false }`, so `{ k: { a: 'x', b: 'y' } }` passes the JSON Schema. `schema.safeParse` of the same value returns `success: false` (verified). Before this change, the `allOf` rejected it too, matching the parser.

2. 🔴 Important `packages/zod/src/v4/core/to-json-schema.ts:497`: A `__proto__` key folded against a catchall member loses the catchall's constraint and gets a meaningless `{}` part. `other.properties?.[key]` reads `Object.prototype` from a plain `properties` object that does not declare `__proto__`. That value is never null, so `?? undeclaredConstraint(other)` is skipped. Fix: use `Object.prototype.hasOwnProperty.call(other.properties ?? {}, key) ? other.properties[key] : undeclaredConstraint(other)`.

   Failure scenario: `z.object({ __proto__: z.string() }).and(z.object({ b: z.number() }).catchall(z.number()))` emits `__proto__: { allOf: [{ type: 'string' }, {}] }` (verified). It should be `allOf: [{ type: 'number' }, { type: 'string' }]`. The key is no longer held to the catchall, while the parser still applies it. The new `__proto__` test only checks that the key is an own property and is required, so it misses this.

3. 🔴 Important `packages/zod/src/v4/core/to-json-schema.ts:541`: An `override` can still have its output overwritten by the fold. The override guard in `foldIntersection` only checks `FOLDABLE_KEYS`, so the union-distribution branch's `assignProps(json, { [keyword]: branches })` replaces `oneOf`/`anyOf` written onto the intersection without warning. Other keys such as `$ref` or `not` written by an override are also kept next to folded object keywords. Fix: also decline when `json` already has any of `UNION_KEYS` (and `$ref`).

   Failure scenario: Take `z.object({ a }).and(z.union([X, Y]))` with an override that sets `ctx.jsonSchema.anyOf = [...]` on the intersection. The fold replaces that `anyOf` with its own distributed branches, which goes against the PR's stated rule that what an override writes wins.

4. 🟡 Nit `packages/zod/src/v4/classic/tests/to-json-schema.test.ts:2997`: The new performance assertion compares two wall-clock timings from the same run, so it can fail on its own. `folded.elapsed < plain.elapsed * 4 + 100` depends on JIT warm-up order and GC pauses. A GC pause or load spike during the second conversion is enough to trip it, and the compile-mode project runs it again. Fix: give it more headroom, or measure the fold pass on its own or by operation count rather than wall time.

   Failure scenario: On a loaded CI runner, a GC pause during `convert(true)` adds more than 100 ms plus 4x the plain time, and the test fails even though the code is correct.

5. 🟡 Nit `packages/zod/src/v4/core/to-json-schema.ts:663`: The new comments break the repo's comment-style rule. Fix: shorten each to a single lowercase fragment. The same problem appears in `json-schema-processors.ts:392` and `to-json-schema.ts:474`, 486, 498, 509, 538 and 540, plus the many new test comments.

   Failure scenario: CLAUDE.md (repo root) says: "Keep comments SHORT AND TIGHT — one lowercase sentence fragment, one clause, no trailing period. Never a capitalized full sentence, and never two of them." Line 663 is several capitalized full sentences: `// After flattening, every member that was extracted is a `$ref`, so the fold sees the final shape. A schema that inherits an intersection — ...`.

6. 🟡 Nit `packages/zod/src/v4/core/to-json-schema.ts:525`: The `foldIntersection` JSDoc is a two-paragraph explanation of why the code works this way, rather than one short sentence saying what it does. The `FOLDABLE_KEYS` JSDoc (line 462) and the `intersections` interface JSDoc (line 143) do the same. Fix: cut each to one sentence describing behavior.

   Failure scenario: CLAUDE.md (repo root) says: "Keep JSDoc as minimal as possible... When a comment is genuinely required, write one short sentence describing behavior — not history, rationale, or examples." The JSDoc at lines 525-533 explains `handleIntersectionResults`, the encoding choice, and the ordering against `extractDefs`.
