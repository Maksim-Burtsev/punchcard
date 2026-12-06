## 🟡 Right shape, notes #1.

Safe to hand to `/punchcard`. The one note is optional cleanup that can land in this PR or right after it.

### 🟡 1 · `param_lists_close` copies the Scala multi-list walk from `param_lists_line1_binding`

`src/search/jvm.rs:402` · The new helper repeats the rule for walking `(a)(b)` parameter lists. If that rule changes in one function, the close-line check and the binding lookup will stop agreeing (*John Ousterhout, A Philosophy of Software Design*; *Martin Fowler, Refactoring*):

```rust
// 🔴 NOW IN PR — src/search/jvm.rs:402 (param_lists_close, added by this diff)
    let mut open = params_open_byte(lines[from])?;
    let mut at = from;
    loop {
        let list = group(Kind::Jvm, lines, at, open)?;
        let next = list.after_close.trim_start();
        if !next.starts_with('(') {                       // ← walk rule, copy 2
// 🔴 NOW IN PR — src/search/jvm.rs:255 (param_lists_line1_binding, existing)
        let scala_next_list = rest.trim_start();
        if !scala_next_list.starts_with('(') {           // ← same walk rule, copy 1
            return None;
        }
        (at, open) = (last, lines[last].len() - scala_next_list.len());
```

```rust
// 🟢 TARGET SHAPE (sketch) — one walker owns "next list starts with '('"; both callers keep
// their current answers (header with no '(' → None; single list → its own close line)
fn param_lists(lines: &[&str], from: usize) -> impl Iterator<Item = Group> { /* ... */ } // proposed
// param_lists_close        → param_lists(lines, h).last().map(|g| g.close_line)
// param_lists_line1_binding → param_lists(lines, from).find(/* binds name */)  // 🟢 must reuse walker
```