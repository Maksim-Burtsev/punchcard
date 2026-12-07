<!-- punchcard design 1/2 sha=4478a217b1ebee6415c366e09577338b810cd17b base=46be5f819645b1593c7e864565eb40dd1858fbfe -->
## 🟡 Right shape, notes #1.

Ready for the next regression check (`/punchcard:verify`): the Kotlin guard is extracted into one helper, and the only note is a copied Rust `mod` pattern.

Design re-read 1/2 · `d2dfe0f4a` → `4478a217b` · base `46be5f819`

### 🟡 1 · Rust `mod` declaration grammar copied inline beside `declares_mod`

`src/app/rust.rs:458` · The column-0 check copies `declares_mod`'s visibility-and-`mod` regex, so a later fix to one pattern leaves the other behind (*John Ousterhout, A Philosophy of Software Design*; *Martin Fowler, Refactoring*):

```rust
// 🔴 NOW IN PR — src/app/rust.rs:48 (declares_mod)
    Regex::new(&format!(
        r"(?m)^\s*(?:pub(?:\([^)]*\))?\s+)?mod\s+{}\b",   // ← indented form of the grammar
// 🔴 NOW IN PR — src/app/rust.rs:458 (path resolution, delta)
            let top = Regex::new(&format!(
                r"^(?:pub(?:\([^)]*\))?\s+)?mod\s+{}\b",  // ← same grammar, column 0 only
```

```rust
// 🟢 TARGET SHAPE (sketch) — one home for the `mod` grammar; the indented callers stay as they are:
fn mod_decl(name: &str, indented: bool) -> Option<Regex> { /* ... */ } // proposed helper
fn declares_mod(text: &str, name: &str) -> bool { /* ... mod_decl(name, true) */ }
// rust.rs:458 must call mod_decl(&full[0], false) and keep the inline-`mod` → None fallback
```

Not part of this re-read: the other `declares_mod` → `self` callers (`src/app/rust/used.rs:132`, `src/app/rust/sysroot.rs:348`, `src/app/rust/chain.rs:1235`) still lack the delta's nested-`mod` rule.

Next: proceed.
