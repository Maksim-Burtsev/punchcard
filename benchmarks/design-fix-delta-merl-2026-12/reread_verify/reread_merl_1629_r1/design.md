<!-- punchcard design 1/2 sha=107093b9cb621b97ceb0fffd9ea3072cb7a4304a base=a8b275da3a251a74e66885c86b9560d2dac4b55b -->
## 🟢 Right shape.

Ready for `/punchcard:verify`. The delta keeps the closed-type proof inside one private `swift_closed` predicate, and the new brace-depth helper reuses the Swift search module's own scanner.

Design re-read 1/2 · `006a2c700` → `107093b9c` · base `a8b275da3`

| # | Check | Assessment | Location |
|---|---|---|---|
| 1 | 🟢 **LAYER** | The closed-type rule stays in the app-side Swift resolver, and its one caller passes the text and span instead of a pre-sliced header | `src/app/swift_typed/bare_call.rs:126` |
| 2 | 🟢 **HOME** | `swift_at_top` sits next to `open_braces` and reuses it, so there is no second brace counter | `src/search/swift_closure.rs:125` |
| 3 | 🟢 **HOUSE** | A project-wide `self.grep` filtered by extension and `in_code` follows the existing `members.rs` lookup pattern | `src/app/swift_typed/bare_call.rs:83` |
| 4 | 🟢 **SCOPE** | One hat: the predicate rewrite, its changelog line and fixtures, with no sibling resolver touched | `src/app/swift_typed/bare_call.rs:59` |

```rust
// 🟢 IN PR — src/search/swift_closure.rs:125 (top-level check reuses the module's brace scanner)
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
