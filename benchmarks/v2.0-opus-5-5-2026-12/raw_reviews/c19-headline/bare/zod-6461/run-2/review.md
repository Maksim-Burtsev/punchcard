I found one real bug in the range. It's in the recursive fold at `packages/zod/src/v4/core/to-json-schema.ts:503`.

**Bug:** when both sides of an intersection declare the same key and that key holds an object, the change merges the two nested objects into one. The parser only merges keys at the top level of an intersection, not inside a key. So with a nested strict object on each side, the parser rejects a value with both sides' keys, but the new JSON Schema accepts it. I ran an example to confirm this. Before the change, the old `allOf` output rejected that value too, matching the parser, so this is a regression.

**Why the PR's numbers don't show it:** its sweep only checks that values the parser accepts are also accepted by the schema. It never checks values the parser rejects.

**Suggested fix:** fold only at the top level and keep `allOf` for keys both sides declare. If nested folding has to stay, skip it whenever a nested part is closed or has a `catchall`.

The rest held up when I checked it: the open/closed table, `catchall` carrying over to the sibling's keys, folding a base object into each branch of a union, the reference and annotation cases where it declines, and the `__proto__` handling. I didn't run the test suite, per your instructions.
