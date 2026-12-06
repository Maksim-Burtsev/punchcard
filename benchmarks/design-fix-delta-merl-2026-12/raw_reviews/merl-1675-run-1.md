## 🟡 Right shape, notes #1.

Mergeable as is. `find` now records whether it searched for a program or was given a path only by leaving `looked` empty, and `listing` has to read that emptiness back as a meaning. A named `Found` case would replace the empty list, but this can wait.

### 🟡 1 · Empty `looked` stands in for "configured path, nothing searched"

`src/servers.rs:187` · Three places now separately work out "a path, not a name": the `contains('/')` checks at `:164` and `:187`, and the `is_empty()` guard at `:325`. The `pub` `Found` enum could carry this as its own case instead (*Martin Fowler, Refactoring*; *Eric Evans, Domain-Driven Design*):

```rust
// 🔴 NOW IN PR — src/servers.rs:187 (find)
    let searched = programs.iter().any(|(name, _)| !name.contains('/')); // ← 2nd '/' test
    Found::Missing {
        names: programs.into_iter().map(|(n, _)| n).collect(),
        looked: (places.iter())
            .filter(|_| searched)                       // ← "not searched" encoded as empty
// 🔴 NOW IN PR — src/servers.rs:325 (listing)
            Found::Missing { names, looked } if looked.is_empty() => { // ← decodes the sentinel
```

```rust
// 🟢 TARGET SHAPE (sketch) — find decides path-vs-name once; empty PATH still lists "none of…":
pub enum Found {
    // ... Server, Off, Missing { names, looked } unchanged
    NotAt(PathBuf),            // 🟢 proposed: configured path that is not an executable
}
```