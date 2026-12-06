## 🟡 Right shape, notes #1…#2.

Mergeable as-is. Both notes are local, reversible cleanups inside `swift_closed`, and either can go in this PR or a follow-up before `/punchcard`.

| # | Severity | Issue | Location |
|---|---|---|---|
| 1 | 🟡 **NOTE** | `swift_closed` adds a second parameter-shadowing check beside `bindings` | `src/app/swift_typed/bare_call.rs:77` |
| 2 | 🟡 **NOTE** | Project-wide Swift grep runs before the cheap guards that could skip it | `src/app/swift_typed/bare_call.rs:83` |

---

### 🟡 1 · `swift_closed` adds a second parameter-shadowing check beside `bindings`

"Is `method` a parameter in scope here?" now has two answers: `bindings`/`swift_params_bind`, and a substring scan that only one branch of `swift_bare_closure_value` runs (*John Ousterhout, A Philosophy of Software Design*; *Diomidis Spinellis, Code Reading*):

```rust
// 🔴 NOW IN PR — src/app/swift_typed/bare_call.rs:77 (swift_closed)
let parameter = |l: &str| {
    l.match_indices(method).any(|(i, _)| {               // ← ad-hoc "`name :`" scan
        l.get(i + method.len()..)
            .is_some_and(|r| r.trim_start().starts_with(':'))
    })
};
// 🔴 NOW IN PR — src/app/swift_typed/bare_call.rs:115 (swift_bare_closure_value)
if !search::bindings(Kind::Swift, text, line1, &method).is_empty() {
    return None;                                         // ← authoritative check
// 🔴 NOW IN PR — src/search/swift.rs:779 (swift_walk)
            if swift_params_bind(&text, name) {          // ← existing parameter rule
```

```rust
// 🟢 TARGET SHAPE (sketch) — swift_walk owns parameter shadowing, header on the cursor line too;
// both callers keep their single `bindings` gate, the top-level (line 132) branch included.
if !search::bindings(Kind::Swift, text, line1, &method).is_empty() {
    return None;                                         // 🟢 the only parameter check
}
// swift_closed: delete `parameter`; it keeps only the type-closure proof
```

---

### 🟡 2 · Project-wide Swift grep runs before the cheap guards that could skip it

The `let Ok(hits) = self.grep(...)` is evaluated before the `&&` chain. So every `d` in an enum, actor or nested type now scans all Swift files, which the old code avoided by guarding first. No measurement is attached (*Martin Fowler, Refactoring*; *David Farley, Modern Software Engineering*):

```rust
// 🔴 NOW IN PR — src/app/swift_typed/bare_call.rs:83 (swift_closed)
let Ok(hits) = self.grep(name, true, false, |p| {
    p.extension().is_some_and(|e| e == "swift")
}) else {
    return false;
};
matches!(ty.keyword.as_deref(), Some("class" | "struct"))   // ← guards run after the scan
    && ty.owner == *name
```

```rust
// 🟢 TARGET SHAPE (sketch) — cheap structural guards first; the grep runs only for a
// top-level, unnested class/struct; same result on every input.
if !(matches!(ty.keyword.as_deref(), Some("class" | "struct")) && ty.owner == *name /* ... */) {
    return false;
}
let Ok(hits) = self.grep(name, true, false, /* ... */) else { return false };
```