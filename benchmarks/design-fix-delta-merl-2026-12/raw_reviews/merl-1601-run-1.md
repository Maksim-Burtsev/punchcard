## 🟡 Right shape, notes #1…#2.

The label now narrows the probe's own answer instead of replacing it. Two hand-written Kotlin checks inside `kotlin_bare_call` duplicate checks the repo already has, and the copies can drift apart.

| # | Severity | Issue | Location |
|---|---|---|---|
| 1 | 🟡 **NOTE** | Receiver on the line above is detected by hand next to `search::unbroken` | `src/app/jvm_typed/top_level.rs:102` |
| 2 | 🟡 **NOTE** | A second `context(` receiver detector with a different scan rule | `src/app/jvm_typed/top_level.rs:112` |

---

### 🟡 1 · Receiver on the line above is detected by hand next to `search::unbroken`

`kotlin_bare_call` gets the joined line from `written`, which uses `unbroken`, then adds its own trailing-dot and comment checks. Other Kotlin `dotted` readers still treat `pot.\nkwbrew` as a bare call (*John Ousterhout, A Philosophy of Software Design*; *George Fairbanks, Just Enough Software Architecture*):

```rust
// 🔴 NOW IN PR — src/app/jvm_typed/top_level.rs:102 (kotlin_bare_call)
let code_above = above
    .iter()
    .rev()
    .map(|l| l.trim())
    .find(|l| !l.is_empty() && !l.starts_with(['/', '*']));  // ← own comment rule
let receiver = before.trim_end().ends_with('.')
    || (before.trim().is_empty() && code_above.is_some_and(|l| l.ends_with('.')));
// 🔴 NOW IN PR — src/search/words.rs:693 (unbroken: house line-joining rule)
let held = |above: &str, below: &str| match kind {
    Kind::Go => above.ends_with('.') && !above.ends_with(".."),  // ← trailing dot: Go only
    Kind::Jvm | Kind::Swift | Kind::Dart => led(below) && ends_a_receiver(above),
```

```rust
// 🟢 TARGET SHAPE (sketch) — one home for "this word hangs off a receiver across lines";
// leading-dot chains, `..` ranges and commented lines must keep their current reading:
Kind::Jvm => (led(below) && ends_a_receiver(above)) || kotlin_trailing_dot(above), // proposed
// kotlin_bare_call then reads only: read.line[..read.word_start].trim_end().ends_with('.')
```

---

### 🟡 2 · A second `context(` receiver detector with a different scan rule

The question "is the enclosing Kotlin function declared with a `context(…)` receiver" now has two answers. The new one skips annotations; the one in `by_name` checks only the nearest non-empty line (*John Ousterhout, A Philosophy of Software Design*; *Martin Fowler, Refactoring*):

```rust
// 🔴 NOW IN PR — src/app/jvm_typed/top_level.rs:112 (kotlin_bare_call)
let context = lines[..header]
    .iter()
    .rev()
    .map(|l| l.trim())
    .take_while(|l| l.starts_with('@') || l.starts_with("context("))  // ← skips annotations
    .any(|l| l.starts_with("context("));
// 🔴 NOW IN PR — src/app/definition/by_name.rs:722 (called_from_top_level_def)
let context = (0..self.line)
    .rev()
    .map(|i| lines[i].trim())
    .find(|l| !l.is_empty())
    .is_some_and(|l| l.starts_with("context("));                  // ← nearest line only
```

```rust
// 🟢 TARGET SHAPE (sketch) — one search:: predicate owns "header carries a context receiver";
// annotations between `context(…)` and `fun` count the same way at both call sites:
pub fn kotlin_context_receiver(lines: &[&str], header0: usize) -> bool { /* ... */ } // proposed
// kotlin_bare_call and called_from_top_level_def both call it   // 🟢 single home
```