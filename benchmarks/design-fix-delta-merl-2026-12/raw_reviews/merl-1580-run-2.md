## 🟡 Right shape, notes #1–#2.

The review fixes sit in the right modules and are safe to merge. Before `/punchcard`, fold the two hand-copied pieces of knowledge back into their existing homes.

| # | Severity | Issue | Location |
|---|---|---|---|
| 1 | 🟡 **NOTE** | New Kotlin lambda-call guard hand-copies a subset of `KOTLIN_KEYWORDS` | `src/app/jvm.rs:756` |
| 2 | 🟡 **NOTE** | `param_lists_close` re-walks the chained parameter lists that `param_lists_line1_binding` already walks | `src/search/jvm.rs:402` |

---

### 🟡 1 · New Kotlin lambda-call guard hand-copies a subset of `KOTLIN_KEYWORDS`

`kotlin_lambda_call` keeps its own 13-word keyword list 30 lines above the file's authoritative `KOTLIN_KEYWORDS`. A keyword added there won't reach this guard, which is the fifth patch on this guard in the #1514 series (*John Ousterhout, A Philosophy of Software Design*; *Martin Fowler, Refactoring*):

```rust
// 🔴 NOW IN PR — src/app/jvm.rs:756 (kotlin_lambda_call)
    const NO_CALL: [&str; 13] = [
        "if",
        "for",
        "while",
        "when",
        // ...                                   ← hand-picked subset of the list below
// 🔴 NOW IN PR — src/app/jvm.rs:787 (existing authority)
const KOTLIN_KEYWORDS: &[&str] = &[
```

```rust
// 🟢 TARGET SHAPE (sketch) — one keyword list; no keyword may count as a lambda callee:
            (c.get(2).is_some() || c.get(3).is_some())
                && !KOTLIN_KEYWORDS.contains(&&c[1])            // 🟢 reuses the authority
                && !words(head.rsplit('=').next().unwrap_or_default()) // 🟢 words() reads it too
```

---

### 🟡 2 · `param_lists_close` re-walks the chained parameter lists that `param_lists_line1_binding` already walks

The rule for where a function's chained (Scala-style) parameter lists end now lives in two loops. `cursor_line_bindings` gates on one and binds with the other, so a new list rule must be added to both in lockstep (*Martin Fowler, Refactoring*; *Kent Beck, Implementation Patterns*):

```rust
// 🔴 NOW IN PR — src/search/jvm.rs:402 (param_lists_close)
    let mut open = params_open_byte(lines[from])?;
    // ...
        let next = list.after_close.trim_start();
        if !next.starts_with('(') {
// 🔴 NOW IN PR — src/search/jvm.rs:255 (param_lists_line1_binding)
        let scala_next_list = rest.trim_start();
        if !scala_next_list.starts_with('(') {   // ← same chaining rule, second copy
```

```rust
// 🟢 TARGET SHAPE (sketch) — one walker owns the chaining rule; both callers keep their answers:
fn param_lists<'a>(lines: &'a [&'a str], from: usize) -> impl Iterator<Item = Group> + 'a { // proposed
    // ... params_open_byte → group → follow `(` after close
}
// 🟢 param_lists_close = param_lists(..).last().map(|g| g.close_line)
// 🟢 param_lists_line1_binding scans param_lists(..) for `name`
```