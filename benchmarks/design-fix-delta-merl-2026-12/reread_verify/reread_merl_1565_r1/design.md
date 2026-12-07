<!-- punchcard design 1/2 sha=8ee3fce31e869fa4c1d298d51b8acbd5d323f452 base=38b0d614be35f6d2cc8a8c28cbad6511d855ca67 -->
## 🟠 Reshape #1 before merge.

Route the new index copy's scratch path through the `src/real.rs` seam and the git-dir scratch convention, then hand to `/punchcard:verify`.

Design re-read 1/2 · `a800e09a2` → `8ee3fce31` · base `38b0d614b`

### 🟠 1 · Index copy bypasses the `real` platform seam with raw `process::id`/`temp_dir`

`src/git.rs:944` · `changed_in`, reached by the browser build's `Review::list`, names its scratch file with raw `std::process::id()`/`std::env::temp_dir()`, while this file's other scratch paths use `crate::real::pid()` under the git dir (*John Ousterhout, A Philosophy of Software Design*; *George Fairbanks, Just Enough Software Architecture*):

```rust
// 🔴 NOW IN PR — src/git.rs:944 (changed_in, new in this delta)
    let copy = std::env::temp_dir().join(format!("merl-index-{}-{n}", std::process::id())); // ← raw OS calls
    let index = git(root, &["rev-parse", "--git-path", "index"])?;
// 🔴 NOW IN PR — src/git.rs:480 (sibling scratch path in the same file)
        let tmp = path.with_file_name(format!(".{}", crate::real::pid()));  // ← house seam
// 🔴 NOW IN PR — src/git.rs:503 (base_tree scratch under the git dir)
        let tmp = parent.join(format!(".{}-{}", self.merge_base, crate::real::pid()));
```

```rust
// 🟢 TARGET SHAPE (sketch) — no raw process/env call on a wasm-reachable path; index copy,
// autoRefreshIndex refresh, removal and the plain-diff fallback when the copy fails stay as they are
let index = root.join(git(root, &["rev-parse", "--git-path", "index"])?);
let copy = index.with_file_name(format!("merl-index-{}-{n}", crate::real::pid())); // 🟢 must use the seam
// ...
```

Next: reshape #1, then proceed (1 of 2 re-reads left).
