<!-- punchcard design 1/2 sha=107093b9cb621b97ceb0fffd9ea3072cb7a4304a base=a8b275da3a251a74e66885c86b9560d2dac4b55b -->
## 🟢 Right shape.

Ready for `/punchcard:verify` — the fix delta keeps the closed-type proof inside `swift_closed` and puts the brace-depth question beside its existing helper.

Design re-read 1/2 · `006a2c700` → `107093b9c` · base `a8b275da3`

| # | Check | Assessment | Location |
|---|---|---|---|
| 1 | 🟢 **LAYER** | The closed-type proof stays in the one private `swift_closed` predicate its single caller already used | `src/app/swift_typed/bare_call.rs:67` |
| 2 | 🟢 **HOME** | New `swift_at_top` reuses the private `open_braces` scanner in the Swift closure module | `src/search/swift_closure.rs:125` |
| 3 | 🟢 **HOUSE** | Project-wide lookup goes through the existing `App::grep` seam, capped against `search::MAX_HITS` | `src/app/swift_typed/bare_call.rs:83` |
| 4 | 🟢 **SCOPE** | Single-hat delta: one predicate, one search helper, a changelog line and fixture rows | `src/app/swift_typed/bare_call.rs:101` |

```rust
// 🟢 IN PR — src/search/swift_closure.rs:125 (depth check beside the scanner it reuses)
pub fn swift_at_top(text: &str, line1: usize) -> bool {
    let at = text
        .split_inclusive('\n')
        .take(line1.saturating_sub(1))
        .map(str::len)
        .sum();
    open_braces(text, at).is_empty()
}
```

Next: proceed.
