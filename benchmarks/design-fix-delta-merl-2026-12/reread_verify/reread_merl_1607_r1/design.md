<!-- punchcard design 1/2 sha=bb7a527cc4cc84ef6c7c825414c074f7383b7e17 base=46be5f819645b1593c7e864565eb40dd1858fbfe -->
## 🟢 Right shape.

Ready for `/punchcard:verify` — each fix lands in the module that owns the fault, and the delta adds no second home or new seam.

Design re-read 1/2 · `36e18a1` → `bb7a527` · base `46be5f8`

| # | Check | Assessment | Location |
|---|---|---|---|
| 1 | 🟢 **LAYER** | The one-builder lock lives inside `Review::base_tree`, the function that owns the shared folder, not in `d`'s caller | `src/git.rs:492` |
| 2 | 🟢 **HOME** | Dropped search threads stay owned by `Background` and are reaped from the existing `definition_tick` | `src/app/background.rs:312` |
| 3 | 🟢 **HOUSE** | The search thread joins the existing thread-name list in `keep_panics_inside`, the same pattern as merman and markdown data | `src/mermaid.rs:355` |
| 4 | 🟢 **SCOPE** | Changes are confined to `#1553` review fixes; new code that uses threads stays behind the `#[cfg(not(target_family = "wasm"))]` background module | `src/app/edit.rs:465` |

```rust
// 🟢 IN PR — src/git.rs:492 (serialization owned by the tree builder itself)
        static ONE_BUILDER: std::sync::Mutex<()> = std::sync::Mutex::new(());
        let _one = ONE_BUILDER.lock().unwrap_or_else(std::sync::PoisonError::into_inner);
        let git_dir = dirs(root).context("no git directory")?.worktree_head_dir;
```

Not part of this re-read: `tutor::fresh` copies `App` fields into the new `App` by hand (`src/tutor.rs:229`), and the delta adds one more entry to that list.

Next: proceed.
