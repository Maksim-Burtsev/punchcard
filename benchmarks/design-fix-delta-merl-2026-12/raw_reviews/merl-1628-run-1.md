## 🟡 Right shape, notes #1.

Fine to go to `/punchcard`. The fix stays inside the Kotlin top-level path, but card #1 shows that the shape of a Kotlin `fun` declaration is now written down in two places.

---

### 🟡 1 · Veto hand-rolls a second Kotlin `fun` recognizer beside `jvm_patterns`

`src/search/kotlin_chain.rs:528` · The veto now uses its own regex for "a Kotlin `fun` named X". It exists because the shared definition pattern can't read `fun <R : Comparable<R>> Shelf.sortedBy(` or `context(Scope) fun`. That gap stays open for every Kotlin `d` lookup, and the two regexes can now drift apart (*John Ousterhout, A Philosophy of Software Design*; *George Fairbanks, Just Enough Software Architecture*):

```rust
// 🔴 NOW IN PR — src/search/kotlin_chain.rs:528 (new veto-only recognizer)
pub fn kotlin_fun_named(name: &str) -> String {
    format!(r"\bfun\b[^=]*[\s.>]{}\s*\(", regex::escape(name))   // ← second home for "Kotlin fun decl"
}
// 🔴 NOW IN PR — src/search/defs.rs:267 (existing owner, used by kotlin_seen_fun for the jump)
        format!(
            r"{mods}fun\s+(?:<[^>]*>\s*)?(?:[\w.]+(?:<[^<>]*(?:<[^<>]*>[^<>]*)*>)?\??\.)?{w}\s*\("
        ),                                                      // ← `<[^>]*>` stops at nested `<R>`; no `context(`
```

```rust
// 🟢 TARGET SHAPE (sketch) — one home for the Kotlin fun-declaration shape. The jump and the veto
// must both accept nested generics and a `context(...)` prefix, and must keep rejecting `val map =`.
pub(super) fn kotlin_fun_pattern(word: &str) -> String { /* ... */ }  // proposed, in defs.rs
// jvm_patterns: patterns.push(kotlin_fun_pattern(word));           // 🟢 replaces line 267's arm
// kotlin_project_fun: self.project_grep(Kind::Jvm, file, &search::kotlin_fun_pattern(name))
```

**What I checked (read-only, nothing built or run):**
- I read the fix diff (`972a9bf1f..a7fc0abfa`), the change description, `CLAUDE.md`/`AGENTS.md`, and the code around each change at HEAD. That includes `kotlin_top_level_body` and `plain_lambdas`, `kotlin_top_level_fun`/`kotlin_seen_fun`, `project_grep` and `project_definitions`, and `jvm_patterns` with the `jvm_mods!` macro.
- I ran all five lenses. Only the duplicated `fun` pattern passed the gate.
- I didn't raise the other candidates. The lambda-walk tail check and the `fun` guard in `plain_lambdas` stay inside one private walk. Switching from `project_definitions` to `project_grep` adds no new layer. The per-lambda project grep was already there before this change. The commit does one thing, and its fixtures cover only this path.
- I rated card #1 as a note, not a blocker. The code is internal and easy to undo, and the veto's looser match only makes `d` show the picker more often. The real fix belongs in `jvm_patterns`, which the jump uses for every Kotlin `fun` lookup.