<!-- punchcard design 1/2 sha=8ee3fce31e869fa4c1d298d51b8acbd5d323f452 base=38b0d614be35f6d2cc8a8c28cbad6511d855ca67 -->
## 🟠 Reshape #1 before merge.

Reshape the index copy in `changed_in` onto the native side of the `src/real.rs` seam, then run `/punchcard:verify`.

Design re-read 1/2 · `a800e09` → `8ee3fce` · base `38b0d61`

### 🟠 1 · Index copy in `changed_in` bypasses the `crate::real` platform seam on the browser build

`src/git.rs:944` · The browser build compiles `changed_in`, but its new code calls raw `std::process::id`/`temp_dir`. Elsewhere `git.rs` uses `crate::real::pid`, and the wasm `GitCommand::env` drops `GIT_INDEX_FILE` (*John Ousterhout, A Philosophy of Software Design*; *George Fairbanks, Just Enough Software Architecture*):

```rust
// 🔴 NOW IN PR — src/git.rs:944 (changed_in, reached by Review::open on wasm too)
    let copy = std::env::temp_dir().join(format!("merl-index-{}-{n}", std::process::id()));
    let index = git(root, &["rev-parse", "--git-path", "index"])?;   // ← extra git call
    let out = if std::fs::copy(root.join(index), &copy).is_ok() {   // ← raw fs, no seam
// 🔴 NOW IN PR — src/git.rs:480 (house pattern in the same file)
        let tmp = path.with_file_name(format!(".{}", crate::real::pid()));
// 🔴 NOW IN PR — src/web.rs:429 (wasm GitCommand ignores the index env)
    pub fn env(&mut self, _: impl AsRef<OsStr>, _: impl AsRef<OsStr>) -> &mut Self {
        self
```

```rust
// 🟢 TARGET SHAPE (sketch) — index copy is native-only and names its file via crate::real::pid;
// wasm or a failed copy keeps the plain `git(root, raw)` diff; parse_name_status unchanged
#[cfg(not(target_family = "wasm"))]
fn refreshed_diff(root: &Path, raw: &[&str]) -> Option<Result<String>> { // proposed helper
    // ... copy index, git_with(.., Some(&copy)), remove copy
}
// 🟢 changed_in keeps: refreshed_diff(..) (None on wasm) .unwrap_or_else(|| git(root, raw))
```

Next: reshape #1, then proceed (1 of 2 re-reads left).
