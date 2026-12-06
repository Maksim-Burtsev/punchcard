## 🟠 Reshape #1 before merge.

Two of the new guards in `swift_closed` work around blind spots in shared helpers. The helpers themselves stay unfixed, so the other code that calls them still has those blind spots. Move each fix into the helper it compensates for, then send to `/punchcard`.

| # | Severity | Issue | Location |
|---|---|---|---|
| 1 | 🟠 **RESHAPE** | A local text scan for parameters stands in for `search::bindings`; the top-level path keeps the gap | `src/app/swift_typed/bare_call.rs:77` |
| 2 | 🟡 **NOTE** | `swift_at_top` is a second answer to "is this a top-level type?" beside the indentation-based `SwiftType.owner` | `src/app/swift_typed/bare_call.rs:89` |

---

### 🟠 1 · A local text scan for parameters stands in for `search::bindings`; the top-level path keeps the gap

The commit message says `search::bindings` misses a parameter on the call's line. Instead of fixing that, `swift_closed` adds its own `name:` text scan. The sibling top-level branch (line 132), which the commit says "has the same gap", stays wrong (*Steve McConnell, Code Complete*; *Adam Tornhill, Software Design X-Rays*):

```rust
// 🔴 NOW IN PR — src/app/swift_typed/bare_call.rs:77 (swift_closed)
        let parameter = |l: &str| {
            l.match_indices(method).any(|(i, _)| {       // ← 2nd binding detector, text-only
                l.get(i + method.len()..)
                    .is_some_and(|r| r.trim_start().starts_with(':'))
            })
        };
// 🔴 NOW IN PR — src/app/swift_typed/bare_call.rs:115 (swift_bare_closure_value)
        if !search::bindings(Kind::Swift, text, line1, &method).is_empty() {
// 🔴 NOW IN PR — src/app/swift_typed/bare_call.rs:132
            None => (self.swift_top_funcs(here, &method), None),  // ← same gap, unguarded
```

```rust
// 🟢 TARGET SHAPE (sketch) — bindings owns "is `method` a parameter of the enclosing func";
// a same-line `func k(each: …) { each { … } }` must count; both branches then inherit it:
// search::bindings(Kind::Swift, …) — Swift arm also reads the enclosing func's params
if !search::bindings(Kind::Swift, text, line1, &method).is_empty() { return None; }
// swift_closed: delete `parameter` and the `.any(parameter)` line-range scan
```

---

### 🟡 2 · `swift_at_top` is a second answer to "is this a top-level type?" beside the indentation-based `SwiftType.owner`

The type's `owner` is still computed by `qualified`, which reads indentation and treats a nested type written at column 0 as top-level. The new brace-depth check only covers this one call site. `overload.rs:121` still uses `owner == name` as its top-level test (*Brian Kernighan & Rob Pike, The Practice of Programming*; *Martin Fowler, Refactoring*):

```rust
// 🔴 NOW IN PR — src/app/swift_typed/bare_call.rs:89 (swift_closed)
            && ty.owner == *name                     // ← indentation-derived owner
            && !name.contains('.')
            && search::swift_at_top(text, around)    // ← brace-derived, local override
// 🔴 NOW IN PR — src/app/swift_typed.rs:989 (swift_type_through)
                    owner: search::qualified(Kind::Swift, &text, h.line1, &name)
                        .unwrap_or_else(|| name.clone()),
```

```rust
// 🟢 TARGET SHAPE (sketch) — SwiftType.owner is the single source for nesting; a type at column 0
// that sits inside an open brace must get its outer type as owner, top-level keeps `name`:
owner: /* qualified(...) cross-checked by search::swift_at_top on the decl's own file */,
// swift_closed keeps only `ty.owner == *name`; overload.rs:121 inherits the fix
```