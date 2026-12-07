<!-- punchcard design 1/2 sha=bb7a527cc4cc84ef6c7c825414c074f7383b7e17 base=46be5f819645b1593c7e864565eb40dd1858fbfe -->
## 🟢 Right shape.

Ready for `/punchcard:verify` — the fix delta keeps each guard in the module that owns its state and adds no new seam.

Design re-read 1/2 · `36e18a105` → `bb7a527cc` · base `46be5f819`

| # | Check | Assessment | Location |
|---|---|---|---|
| 1 | 🟢 **LAYER** | The builder serialization sits inside `Review::base_tree`, which owns the pid-named temp folder | `src/git.rs:492` |
| 2 | 🟢 **HOME** | Dropped-thread handles, reaping and the panic re-raise all live in `background.rs` beside `Searcher` | `src/app/background.rs:282` |
| 3 | 🟢 **HOUSE PATTERN** | The search thread joins the existing named-thread list in `keep_panics_inside` | `src/mermaid.rs:355` |
| 4 | 🟢 **SCOPE** | Autosave waits on the existing `searching()` query, not on a new flag | `src/app/edit.rs:466` |

```rust
// 🟢 IN PR — src/app/background.rs:281 (drop hands the thread to the reaper, returns lent walks)
searcher.dropped.store(true, Ordering::Relaxed);
self.background.dropped.push(searcher.thread);
self.warming.retain(|_, walk| walk.is_some());
```

Next: proceed.
