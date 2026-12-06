## 🟠 Reshape #1 before merge.

Give "this path starts at a `mod` the file declares" a single helper that every resolver uses, then hand the branch to `/punchcard`. The Kotlin changes are sound: `jvm_made` and the destructured `to` path now share one guard, `jvm_made_found` + `called_not_made`.

### 🟠 1 · The rule for when a file-declared `mod` maps to `self::` now differs across resolvers

The nested-module fix changes the rule at only one of the six `declares_mod` sites. It does this with an inline copy of the `declares_mod` regex, so each resolver now has its own definition of "a `mod` of this file's module" (*John Ousterhout, A Philosophy of Software Design*; *Martin Fowler, Refactoring*):

```rust
// 🔴 NOW IN PR — src/app/rust.rs:456 (rust_crate_path: column-0 copy + inline-mod guard)
if full.len() > 1 && declares_mod(text, &full[0]) {
    let lines: Vec<&str> = text.lines().collect();
    let top = Regex::new(&format!(
        r"^(?:pub(?:\([^)]*\))?\s+)?mod\s+{}\b",   // ← second copy of declares_mod's regex
        regex::escape(&full[0])
    ))
    .is_ok_and(|re| lines.iter().any(|l| re.is_match(l)));
    if !top || search::rust_inline_mod(&lines, self.line).is_some() {
// 🔴 NOW IN PR — src/app/rust.rs:953 (same rule, inline-mod guard only, no column-0 check)
if let Some(first) = path.first()
    && declares_mod(&text, first)
    && search::rust_inline_mod(&lines, line0).is_none()
// 🔴 NOW IN PR — src/app/rust/used.rs:132 (same rule, neither guard)
Some((root, _)) if declares_mod(text, root) => ("self", used.path.as_slice()),
```

```rust
// 🟢 TARGET SHAPE (sketch) — one predicate owns "first segment is a mod of the file's module";
// it keeps declares_mod's pub/pub(crate) forms and the cursor-in-inline-mod case.
fn file_mod_root(lines: &[&str], line0: usize, name: &str) -> bool { // proposed, beside declares_mod
    // ... column-0 `mod name` declared && rust_inline_mod(lines, line0).is_none()
}
// 🟢 rust.rs:456, rust.rs:953, chain.rs:1235, used.rs:132/198, sysroot.rs:348 must all call it
```