<!-- punchcard design 1/2 sha=8ee3fce31e869fa4c1d298d51b8acbd5d323f452 base=38b0d614be35f6d2cc8a8c28cbad6511d855ca67 -->
## 🟠 Reshape #1 before merge.

Route the index copy's name through the `src/real.rs` platform seam before `/punchcard` — `changed_in` is reached from the browser build.

Design re-read 1/2 · `a800e09a2` → `8ee3fce31` · base `38b0d614b`

### 🟠 1 · Index-copy name calls `std::process::id()` past the `real::pid()` seam

`src/git.rs:944` · The delta adds a raw process call on a path `web.rs` `merl_review` reaches via `Review::open`, while AGENTS.md routes such calls through `src/real.rs`, as every other temp name does (*John Ousterhout, A Philosophy of Software Design*; *George Fairbanks, Just Enough Software Architecture*):

```rust
// 🔴 NOW IN PR — src/git.rs:944 (changed_in)
    let copy = std::env::temp_dir().join(format!("merl-index-{}-{n}", std::process::id()));
// ↑ second way to name a temp file: raw std::process, not the platform seam
// 🔴 NOW IN PR — src/git.rs:480 (same file, existing house pattern)
        let tmp = path.with_file_name(format!(".{}", crate::real::pid()));
// 🔴 NOW IN PR — src/real.rs:37 (the seam AGENTS.md names for wasm32-wasip1)
#[cfg(not(target_family = "wasm"))]
pub fn pid() -> u32 {
    std::process::id()
}
```

```rust
// 🟢 TARGET SHAPE (sketch) — changed_in names its copy through the existing seam;
// native naming unchanged, the wasm build keeps no direct std::process call:
    let copy = std::env::temp_dir().join(format!("merl-index-{}-{n}", crate::real::pid()));
    // ... rest of changed_in unchanged
```

Next: reshape #1, then proceed (1 of 2 re-reads left).
