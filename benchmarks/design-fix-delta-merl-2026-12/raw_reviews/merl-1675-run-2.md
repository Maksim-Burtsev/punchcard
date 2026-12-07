Done reading. Here is the review:

## 🟡 Right shape, notes #1…#2.

Mergeable as is. Two small duplicated-knowledge notes are worth folding in before `/punchcard`.

| # | Severity | Issue | Location |
|---|---|---|---|
| 1 | 🟡 **NOTE** | Listing hand-rolls the app's `node_modules` ancestor walk with a different bound | `src/servers.rs:342` |
| 2 | 🟡 **NOTE** | "A path was named" is encoded twice and signalled to the listing as an empty `looked` | `src/servers.rs:187` |

---

### 🟡 1 · Listing hand-rolls the app's `node_modules` ancestor walk with a different bound

The diagnostic copies `search::node_modules`'s ancestor walk inline, bounded by the worktree top where the app's walk stops at `self.root`, so the listing and what the app resolves can drift apart (*John Ousterhout, A Philosophy of Software Design*; *George Fairbanks, Just Enough Software Architecture*):

```rust
// 🔴 NOW IN PR — src/servers.rs:342 (listing)
let without_node_modules = checkouts(&folder).is_some_and(|(_, top)| {
    !(folder.ancestors())
        .take_while(|d| d.starts_with(&top))            // ← second copy of the walk
        .any(|d| d.join("node_modules").is_dir())
});
// 🔴 NOW IN PR — src/search/scope.rs:457 (the resolver `d` uses via external.rs:918)
pub fn node_modules(root: &Path, file: &Path) -> Vec<PathBuf> {
    file.ancestors()
        .take_while(|dir| dir.starts_with(root))       // ← bounded by the app's root
```

```rust
// 🟢 TARGET SHAPE (sketch) — one walk decides which node_modules a folder sees;
// the bound (root vs worktree top) is picked once, deliberately, for both callers:
let without_node_modules = checkouts(&folder)
    .is_some_and(|(_, top)| crate::search::node_modules(&top, &folder).is_empty()); // 🟢 reuse
```

---

### 🟡 2 · "A path was named" is encoded twice and signalled to the listing as an empty `looked`

`find` checks `name.contains('/')` in two places. The listing then has to read an empty `looked` vector as meaning "a path was named". A named variant would carry that fact on its own (*John Ousterhout, A Philosophy of Software Design*; *Kent Beck, Implementation Patterns*):

```rust
// 🔴 NOW IN PR — src/servers.rs:163 (find, lookup branch)
let program = if name.contains('/') {
// 🔴 NOW IN PR — src/servers.rs:187 (find, Missing construction)
let searched = programs.iter().any(|(name, _)| !name.contains('/'));
// 🔴 NOW IN PR — src/servers.rs:325 (listing decodes the emptiness)
Found::Missing { names, looked } if looked.is_empty() => {
```

```rust
// 🟢 TARGET SHAPE (sketch) — the path-vs-name rule lives in one place, and `Found` says which
// case happened; an empty search list (no PATH, no home) stays a plain `Missing`:
fn named_path(name: &str) -> Option<PathBuf> { /* ... */ }  // proposed single rule
enum Found { Server(Server), Off, NotAt(Vec<String>), Missing { names, looked } } // proposed
```