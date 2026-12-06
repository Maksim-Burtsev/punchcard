## 🟡 Right shape, notes #1.

You can hand this to `/punchcard`. Checking the probe's answer against `kotlin_bare_call` is a sound design. The note below is non-blocking, internal clean-up: one rule about the enclosing function lives only in the label path.

---

### 🟡 1 · Context-receiver guard and header lookup sit outside the shared top-level door

`src/app/jvm_typed/top_level.rs:109` · The label path finds the enclosing function in its own way (the nearest line starting at column 0), then checks it for a `context(…)` receiver. The two type-inference callers of `kotlin_top_level_fun` never consult that check (*John Ousterhout, A Philosophy of Software Design*; *Martin Fowler, Refactoring*):

```rust
// 🔴 NOW IN PR — src/app/jvm_typed/top_level.rs:109 (kotlin_bare_call)
let header = above
    .iter()
    .rposition(|l| l.starts_with(|c: char| !c.is_whitespace()))?; // ← 2nd header finder
let context = lines[..header]
    .iter()
    .rev()
    .map(|l| l.trim())
    .take_while(|l| l.starts_with('@') || l.starts_with("context("))
    .any(|l| l.starts_with("context("));                            // ← guard only on label path
// 🔴 NOW IN PR — src/search/kotlin_chain.rs:457 (fun_body, behind kotlin_top_level_body)
        .and_then(|at| scope_of(lines, at))                         // ← 1st header finder
// 🔴 NOW IN PR — src/app/definition/by_name.rs:722 (3rd copy of the context check)
                let context = (0..self.line)
```

```rust
// 🟢 TARGET SHAPE (sketch) — search::kotlin_top_level_body owns "enclosing top-level fun" incl.
// its context(…)/annotation lines, using scope_of's header; kotlin_bare_call keeps receiver only
pub fn kotlin_top_level_body(text: &str, line1: usize, ahead: &str) -> bool {
    // ... fun_body(...) header k; 🟢 must reject when lines above k carry `context(`
}
```

**What I checked:**

- **Layer:** the fix narrows the probe's answer (`kotlin_narrowed`) instead of replacing it, so `goto_definition` is still where the answer comes from.
- **Duplicates:** I grepped for other `context(` checks and for every caller of `kotlin_top_level_fun`. It has three: the label path, `kotlin_top_level_returned` (called from `src/app/jvm_typed.rs:311` and `:945`), and `kotlin_top_level_component` (called from `:336`).
- **Not covered:** this review was read-only, so I make no claims about how the two type-inference paths behave at runtime.