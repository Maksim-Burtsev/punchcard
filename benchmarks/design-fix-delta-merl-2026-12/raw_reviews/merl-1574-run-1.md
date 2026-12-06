## 🟡 Right shape, notes #1.

Ready for `/punchcard`. The fix delta is small and stays inside each language's own layer, but the PHP rule "namespaces ignore case" was applied to only one of the file's four namespace comparisons.

### 🟡 1 · PHP namespace case rule applied at one of four comparisons

`src/app/php.rs:555` · The PR now treats PHP namespaces as case-insensitive, but only at this one comparison. Three sibling comparisons in the same file still use `==`, so the next case fix has to find each of them by hand (*John Ousterhout, A Philosophy of Software Design*; *Martin Fowler, Refactoring*):

```rust
// 🔴 NOW IN PR — src/app/php.rs:555 (php_class: case-insensitive)
                    .is_none_or(|f| namespaced(&t, h.line1 - 1).eq_ignore_ascii_case(f));
// 🔴 NOW IN PR — src/app/php.rs:171 (php_functions_in: still exact)
                    && search::php_namespace(search::php_block(&t, at)).unwrap_or_default() == ns
// 🔴 NOW IN PR — src/app/php.rs:255 (vendor class path: still exact)
        if search::php_namespace(search::php_block(&t, class)).unwrap_or_default() != ns {
```

```rust
// 🟢 TARGET SHAPE (sketch) — one home for "PHP namespace names ignore case"; empty ns stays global
pub fn php_same_namespace(a: &str, b: &str) -> bool {   // proposed, beside php_namespace
    a.eq_ignore_ascii_case(b)                           // 🟢 the one place that knows the rule
}
// php.rs:171, :242, :255 and :555 all call it instead of `==` / `!=` / inline eq_ignore_ascii_case
```

The other three changes in the delta didn't produce findings:
- **Python path fallback** (`early.rs:225`): an unresolved dotted path now falls through to the normal lookup again.
- **Kotlin `called` flag**: the code passes the flag down the same way the C and Dart lookups already do (`c.rs:338`, `dart.rs:958`).
- **Fixtures**: each change has its own test fixture.

This was a read-only review of the `0fb0e8bcdf..dfe5d9d0d` fix delta. I didn't build or run anything.