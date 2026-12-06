## 🟢 Right shape.

Ready for `/punchcard`. The three review fixes each go back to master's answer inside the function that already owns that language's decision, and no new type or shared layer is added.

| # | Check | Assessment | Location |
|---|---|---|---|
| 1 | 🟢 **LAYER** | The Python dotted-path guard returns `false` on an empty lookup, so the generic lookup runs after it and the shortcut no longer makes the final call | `src/app/definition/early.rs:225` |
| 2 | 🟢 **HOME** | The call-site test `a.tail.trim_start().starts_with(...)` is written the same way as the sibling `call` checks in the same file; the dart.rs resolver already passes a `called: bool` like this one | `src/app/definition/members.rs:47` |
| 3 | 🟢 **HOUSE PATTERN** | The PHP namespace match uses `eq_ignore_ascii_case`, which this file already uses for `self` and `static` | `src/app/php.rs:555` |
| 4 | 🟢 **SCOPE** | Single-purpose diff: three narrow fallbacks to master plus their fixtures, with no restructuring mixed in | `src/app/jvm_typed.rs:488` |

```rust
// 🟢 IN PR — src/app/definition/early.rs:225 (an empty lookup lets the generic path answer)
let Some(found) = self
    .imported_definitions(kind, here, word, chain, std::slice::from_ref(top))
    .filter(|f| !f.is_empty())
else {
    return false;
};
```