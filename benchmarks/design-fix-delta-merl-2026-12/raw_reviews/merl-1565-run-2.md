## 🟠 Reshape #1 before merge.

Before `/punchcard`, move the scratch index onto the repo's existing pid/scratch-dir seam. Then make the temp-index helper own the copy, the refresh and the cleanup.

| # | Severity | Issue | Location |
|---|---|---|---|
| 1 | 🟠 **RESHAPE** | Scratch index copy bypasses the `real::pid` seam and merl's git-dir scratch home | `src/git.rs:942` |
| 2 | 🟡 **NOTE** | "Refresh only on a private index" is split between caller and runner, overriding `READ_ONLY` | `src/git.rs:947` |

---

### 🟠 1 · Scratch index copy bypasses the `real::pid` seam and merl's git-dir scratch home

`changed_in` is reached from the browser's `Review::open` (`src/web.rs:121`), yet it mints scratch files with raw `std::process::id()` and a system temp dir. Every other non-test scratch file in this module uses `crate::real::pid()` under `<git-dir>/merl/`, as AGENTS.md requires (*John Ousterhout, A Philosophy of Software Design*; *George Fairbanks, Just Enough Software Architecture*):

```rust
// 🔴 NOW IN PR — src/git.rs:942 (changed_in)
    static COPIES: std::sync::atomic::AtomicUsize = std::sync::atomic::AtomicUsize::new(0);
    let n = COPIES.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
    let copy = std::env::temp_dir().join(format!("merl-index-{}-{n}", std::process::id()));
// 🔴 NOW IN PR — src/git.rs:480 (base file: house pattern)
        let tmp = path.with_file_name(format!(".{}", crate::real::pid()));
// 🔴 NOW IN PR — src/git.rs:503 (base_tree: house pattern, scratch under <git-dir>/merl)
        let tmp = parent.join(format!(".{}-{}", self.merge_base, crate::real::pid()));
```

```rust
// 🟢 TARGET SHAPE (sketch) — scratch index lives where merl's other scratch lives and is named
// through the native/wasm seam; the fallback to a plain `git(root, raw)` stays when copying fails
let scratch = dirs(root).map(|d| d.worktree_head_dir.join("merl"));          // 🟢 existing GitDirs
let copy = scratch.map(|s| s.join(format!(".index-{}-{n}", crate::real::pid()))); // 🟢 must use real::pid
// ...
```

---

### 🟡 2 · "Refresh only on a private index" is split between caller and runner, overriding `READ_ONLY`

The #1542 guarantee now holds only by convention. `READ_ONLY` pins `autoRefreshIndex=false`, then `changed_in` overrides it with `-c …=true` and separately hands `git_with` an index, so the next caller to copy that `-c` without an index file rewrites the agent's index again (*John Ousterhout, A Philosophy of Software Design*; *Kent Beck, Implementation Patterns*):

```rust
// 🔴 NOW IN PR — src/git.rs:76 (READ_ONLY)
const READ_ONLY: [&str; 3] = ["--no-optional-locks", "-c", "diff.autoRefreshIndex=false"];
// 🔴 NOW IN PR — src/git.rs:945 (changed_in)
    let index = git(root, &["rev-parse", "--git-path", "index"])?;
    let out = if std::fs::copy(root.join(index), &copy).is_ok() {
        let refresh = [&["-c", "diff.autoRefreshIndex=true"][..], raw].concat(); // ← caller re-enables
        let out = git_with(root, &refresh, Some(&copy));                       // ← index passed apart
        drop(std::fs::remove_file(&copy));                                       // ← caller cleans up
```

```rust
// 🟢 TARGET SHAPE (sketch) — one private helper owns copy → refresh-on-copy → remove; the
// worktree's index is never refreshed, and a failed copy keeps the plain read-only run
fn git_on_index_copy(root: &Path, args: &[&str]) -> Result<String> { /* ... */ } // proposed
fn changed_in(root: &Path, raw: &[&str]) -> Result<Vec<ReviewFile>> {
    Ok(parse_name_status(&git_on_index_copy(root, raw)?))                   // 🟢 keeps one door
}
```