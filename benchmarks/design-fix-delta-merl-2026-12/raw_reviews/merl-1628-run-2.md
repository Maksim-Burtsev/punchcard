## 🟡 Right shape, notes #1.

Non-blocking: the fix can go to `/punchcard`. Before more Kotlin-declaration rules arrive, put the new `fun` grammar in the same place as the JVM definition patterns.

---

### 🟡 1 · Veto adds a second Kotlin `fun`-declaration grammar outside `defs.rs`

`src/search/kotlin_chain.rs:528` · The veto now uses its own pattern for "Kotlin fun named X" in `kotlin_chain.rs`. The definition pattern in `defs.rs` already covers that fact, and the two have already drifted: only the new one accepts `context(...)` prefixes and `override` members not at line start. Future receiver or modifier shapes will need edits in both places (*John Ousterhout, A Philosophy of Software Design*; *Martin Fowler, Refactoring*).

```rust
// 🔴 NOW IN PR — src/search/kotlin_chain.rs:528 (veto grammar, unanchored, loose)
pub fn kotlin_fun_named(name: &str) -> String {
    format!(r"\bfun\b[^=]*[\s.>]{}\s*\(", regex::escape(name))  // ← second fun grammar
}
// 🔴 NOW IN PR — src/search/defs.rs:267 (canonical Kotlin fun definition in jvm_patterns)
        format!(
            r"{mods}fun\s+(?:<[^>]*>\s*)?(?:[\w.]+(?:<[^<>]*(?:<[^<>]*>[^<>]*)*>)?\??\.)?{w}\s*\("
        ),                                                      // ← same fact, other rules
```

```rust
// 🟢 TARGET SHAPE (sketch) — one home for "Kotlin fun named X" in defs.rs, next to jvm_patterns;
// the veto keeps its loose, unanchored reach, and the existing jvm_patterns users keep the anchored form.
pub fn kotlin_fun_named(word: &str) -> String { /* ... */ }   // proposed: moved into defs.rs
fn jvm_patterns(word: &str) -> Vec<String> {
    // ... 🟢 the fun arm must sit beside kotlin_fun_named so both change together
}
```