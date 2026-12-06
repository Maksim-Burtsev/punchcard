## 🟠 Reshape #1…#2 before merge.

Before `/punchcard`, take out the second Kotlin lambda scanner and move the Rust "file-level `mod` → `self::`" rule into one helper.

| # | Severity | Issue | Location |
|---|---|---|---|
| 1 | 🟠 **RESHAPE** | Kotlin destructuring copies the existing lambda-binder regex and adds a second open-at-cursor scanner | `src/search/kotlin_chain.rs:147` |
| 2 | 🟠 **RESHAPE** | Top-level-`mod` rule is fixed in one of several `declares_mod → self` copies | `src/app/rust.rs:458` |

---

### 🟠 1 · Kotlin destructuring copies the existing lambda-binder regex and adds a second open-at-cursor scanner

The `search` module already has a way to find which lambda binds a name and is still open at a column; this adds a second one, so future fixes have to be made in both (*John Ousterhout, A Philosophy of Software Design*; *Martin Fowler, Refactoring*):

```rust
// 🔴 NOW IN PR — src/search/kotlin_chain.rs:147 (kotlin_destructured)
    static LAMBDA: std::sync::LazyLock<Regex> = std::sync::LazyLock::new(|| {
        Regex::new(r"\{\s*([^{}]*?)\s*->").expect("the regex is a literal") // ← same as KOTLIN
// ...
        let open = |start: usize| {                    // ← own brace-depth "still open" test
            let mut depth = 0i32;
// 🔴 NOW IN PR — src/search/jvm_rebound.rs:396 (lambda_binders, existing)
    static KOTLIN: std::sync::LazyLock<Regex> = std::sync::LazyLock::new(|| {
        Regex::new(r"\{\s*([^{}]*?)\s*->").expect("the regex is a literal") // ← original copy
// 🔴 NOW IN PR — src/search/jvm_rebound.rs:464 (existing open-at-col primitive)
pub(super) fn lambda_open_at(line: &str, at: &std::ops::Range<usize>, col: usize) -> bool {
```

```rust
// 🟢 TARGET SHAPE (sketch) — one home for "lambda binding `name`, open at col"; None col answers nothing
use super::jvm_rebound::{lambda_binders, lambda_open_at};   // 🟢 same as scala_rebound's import
let (_, at) = lambda_binders(code, false).into_iter()
    .filter(|(n, at)| n == name && lambda_open_at(code, at, col?)).last()?;
let names = LIST.captures(code.get(at.clone())?)? // ... read `(a, b)` list from that binder
// ... EACH on code[..at.start] keeps the forEach/onEach source rule
```

---

### 🟠 2 · Top-level-`mod` rule is fixed in one of several `declares_mod → self` copies

The "a path rooted at a `mod` this file declares means `self::X`" rule is still keyed on `declares_mod` at about seven sites. The column-0 check is applied in only one of them, and `rust_resolve` has only the inline-`mod` half (*Steve McConnell, Code Complete*; *Adam Tornhill, Software Design X-Rays*):

```rust
// 🔴 NOW IN PR — src/app/rust.rs:47 (shared predicate, matches any indent)
fn declares_mod(text: &str, name: &str) -> bool {
    Regex::new(&format!(
        r"(?m)^\s*(?:pub(?:\([^)]*\))?\s+)?mod\s+{}\b",
// 🔴 NOW IN PR — src/app/rust.rs:458 (rust_crate_path: column-0 copy, this site only)
            let top = Regex::new(&format!(
                r"^(?:pub(?:\([^)]*\))?\s+)?mod\s+{}\b", // ← second definition, no \s*
// 🔴 NOW IN PR — src/app/rust.rs:953 (rust_resolve: inline-mod half only)
            && declares_mod(&text, first)
            && search::rust_inline_mod(&lines, line0).is_none()
```

```rust
// 🟢 TARGET SHAPE (sketch) — one predicate owns "path root is this file's top-level mod";
// every `declares_mod(..) => "self"` site (rust.rs, used.rs, chain.rs, sysroot.rs) calls it
fn file_mod_root(text: &str, lines: &[&str], line0: usize, name: &str) -> bool { // proposed
    // ... column-0 `mod name` decl && search::rust_inline_mod(lines, line0).is_none()
}
```

The fix commit also turns `jvm_made`'s `Name(…)` guard into shared `called_not_made`/`jvm_made_found` helpers and calls them from `kotlin_top_level_component`. That consolidation is the right shape and is not flagged.