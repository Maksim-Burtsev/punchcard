## 🟢 Right shape.

Ready for `/punchcard`: `within()` no longer depends on whether something else in the process called `stdlib()` first, and both functions now build the stubs' path from one private `location()`.

| # | Check | Assessment | Location |
|---|---|---|---|
| 1 | 🟢 **HOME** | The `~/.cache/merl/typeshed/<COMMIT>/stdlib` path is built only in private `location()`. `stdlib()` and `within()` both call it, so `within()` no longer duplicates the path | `src/typeshed.rs:8` |
| 2 | 🟢 **LAYER** | `within()` dropped its read of the process-wide `DIR` `OnceLock`. That cache now only remembers whether the unpack happened, and `within()` works out the location itself instead of copying that state | `src/typeshed.rs:21` |
| 3 | 🟢 **HOUSE** | The new test re-runs the test binary as a child with its own `HOME`, the same way `src/clock.rs:248` and `src/app/tests/outside.rs:111` already do | `src/typeshed.rs:77` |
| 4 | 🟢 **SCOPE** | One change only: the path is derived once, `unpacked()` takes the final directory, and only the changelog wording and the child-exit check in `outside.rs` follow from it. The callers in `python.rs` and `imports.rs` are unchanged | `src/typeshed.rs:31` |

```rust
// 🟢 IN PR — src/typeshed.rs:17 (both public doors derive from one private location)
pub fn stdlib() -> Option<&'static Path> {
    DIR.get_or_init(|| unpacked(&location()?)).as_deref()
}

pub fn within(path: &Path) -> Option<&Path> {
    path.strip_prefix(location()?).ok()
}
```