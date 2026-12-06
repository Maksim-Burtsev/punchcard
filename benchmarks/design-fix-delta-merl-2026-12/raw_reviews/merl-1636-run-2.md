## 🟢 Right shape.

This is ready for `/punchcard`. The fix commit moves the stubs' path into one private `location()`, so `within()` no longer depends on whether `stdlib()` has unpacked them yet.

| # | Check | Assessment | Location |
|---|---|---|---|
| 1 | 🟢 **HOME** | The typeshed path (`home/.cache/merl/typeshed/<COMMIT>/stdlib`) is built in only one place, `location()`. Both `stdlib()` and `within()` call it, and `unpacked()` receives the finished directory instead of rebuilding `"stdlib"` itself. | `src/typeshed.rs:8` |
| 2 | 🟢 **LAYER** | `within()` now asks where the stubs live, not whether `DIR` has been filled yet. The unpack side effect stays in `stdlib()`. Its two callers (`runtime_class` and the annotated test harness) keep the same signature. | `src/typeshed.rs:21` |
| 3 | 🟢 **STATE** | `DIR` still caches only the result of unpacking. Nothing outside the module reads that cache, so no caller depends on which code path unpacked first. | `src/typeshed.rs:17` |
| 4 | 🟢 **SCOPE** | The commit only changes `typeshed.rs`, plus a child-process check in `outside.rs` and an updated changelog line. Sibling `home_dir()` path helpers (`theme.rs`, `stats.rs`) are untouched. | `src/typeshed.rs:31` |

```rust
// 🟢 IN PR — src/typeshed.rs:17 (one location, two readers; only stdlib() unpacks)
pub fn stdlib() -> Option<&'static Path> {
    DIR.get_or_init(|| unpacked(&location()?)).as_deref()
}

pub fn within(path: &Path) -> Option<&Path> {
    path.strip_prefix(location()?).ok()
}
```