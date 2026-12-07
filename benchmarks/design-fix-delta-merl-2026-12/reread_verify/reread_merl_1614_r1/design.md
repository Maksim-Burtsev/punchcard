<!-- punchcard design 1/2 sha=4478a217b1ebee6415c366e09577338b810cd17b base=46be5f819645b1593c7e864565eb40dd1858fbfe -->
## 🟠 Reshape #1 and #2 before merge.

Reuse the existing Kotlin lambda-binder helpers and `declares_mod`'s grammar in the two touched functions, then hand the change to the next regression check.

Design re-read 1/2 · `d2dfe0f4a` → `4478a217b` · base `46be5f819`

| # | Severity | Issue | Location |
|---|---|---|---|
| 1 | 🟠 **RESHAPE** | Kotlin destructuring re-implements the lambda-binder scan `jvm_rebound` already owns | `src/search/kotlin_chain.rs:147` |
| 2 | 🟠 **RESHAPE** | Rust path resolution adds a second copy of `declares_mod`'s `mod` grammar | `src/app/rust.rs:458` |

---

### 🟠 1 · Kotlin destructuring re-implements the lambda-binder scan `jvm_rebound` already owns

The delta copies `jvm_rebound`'s Kotlin lambda regex word for word and hand-rolls its own "declares the name" and "still open at the column" checks, so the two scans can drift (*John Ousterhout, A Philosophy of Software Design*; *George Fairbanks, Just Enough Software Architecture*):

```rust
// 🔴 NOW IN PR — src/search/kotlin_chain.rs:147 (kotlin_destructured)
    static LAMBDA: std::sync::LazyLock<Regex> = std::sync::LazyLock::new(|| {
        Regex::new(r"\{\s*([^{}]*?)\s*->").expect("the regex is a literal") // ← copied regex
    });
// src/search/kotlin_chain.rs:173
        let open = |start: usize| {                    // ← second "lambda open at col" rule
            let mut depth = 0i32;
// src/search/jvm_rebound.rs:396 (lambda_binders, already used with lambda_open_at)
    static KOTLIN: std::sync::LazyLock<Regex> = std::sync::LazyLock::new(|| {
        Regex::new(r"\{\s*([^{}]*?)\s*->").expect("the regex is a literal") // ← original
```

```rust
// 🟢 TARGET SHAPE (sketch) — one home for "which open lambda binds `name`"; a plain
// parameter still answers None, and `col: None` still means end of line:
let (_, at) = super::jvm_rebound::lambda_binders(code, false).into_iter()
    .filter(|(n, at)| n == name && super::jvm_rebound::lambda_open_at(code, at, end))
    .last()?;                                       // 🟢 must keep the innermost lambda
// ... LIST on code[at] for the names, EACH on code[..at.start] for the source
```

---

### 🟠 2 · Rust path resolution adds a second copy of `declares_mod`'s `mod` grammar

The touched resolver builds a column-0 variant of `declares_mod`'s visibility-and-`mod` regex inline, so a change to the declaration grammar in one leaves the other silently wrong (*John Ousterhout, A Philosophy of Software Design*; *Martin Fowler, Refactoring*):

```rust
// 🔴 NOW IN PR — src/app/rust.rs:458 (inline copy in the touched resolver)
            let top = Regex::new(&format!(
                r"^(?:pub(?:\([^)]*\))?\s+)?mod\s+{}\b",  // ← same grammar, no indent
                regex::escape(&full[0])
            ))
// src/app/rust.rs:48 (declares_mod)
    Regex::new(&format!(
        r"(?m)^\s*(?:pub(?:\([^)]*\))?\s+)?mod\s+{}\b",  // ← the existing home
```

```rust
// 🟢 TARGET SHAPE (sketch) — one `mod`-declaration pattern beside `declares_mod`; the
// column-0 check and the cursor-in-inline-mod check keep their current answers:
fn declares_top_mod(text: &str, name: &str) -> bool { /* ... */ } // proposed, shares pattern
// in the touched resolver:
// if !declares_top_mod(text, &full[0]) || search::rust_inline_mod(&lines, self.line).is_some()
```

Not part of this re-read: `rust_inline_mod_past` (`src/search/rust.rs`) keeps a third, pre-existing `mod` regex that could later share the same pattern.

Next: reshape #1 and #2, then proceed (1 of 2 re-reads left).
