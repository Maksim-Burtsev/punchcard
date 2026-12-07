I've finished checking the diff and the relevant design principles, and I'm writing up the review now.

## 🟡 Right shape, notes #1.

The search fixes can merge; when convenient, give the settings that `main` sets one home so `tutor::fresh` can't drop the next one.

### 🟡 1 · `tutor::fresh` copies the main-set settings into the new App by hand, one field at a time

`src/tutor.rs:228` · Which settings `main` puts on the App is written down twice: once in `main.rs` and again as copy lines in `fresh`. `waits` was missing from that copy list, which is how this PR's regression happened, and the fix adds one more line instead of closing the gap (*John Ousterhout, A Philosophy of Software Design*; *Martin Fowler, Refactoring*):

```rust
// 🔴 NOW IN PR — src/tutor.rs:228 (fresh)
    new.config = a.config.take();
    new.autosave = a.autosave;
    new.no_watch = a.no_watch;                     // ← main.rs:636 sets it, copied here
    #[cfg(not(target_family = "wasm"))]
    {
        new.background.waits = a.background.waits; // ← main.rs:639 sets it, copied here
    }
    (new.view_w, new.view_h, new.tree_h) = (a.view_w, a.view_h, a.tree_h);
// 🔴 NOW IN PR — src/main.rs:636 (event_loop)
    app.no_watch = open_file_dir_watcher.is_none();
    // ...
    app.background.waits = Some(app::SEARCHING_AFTER);
```

```rust
// 🟢 TARGET SHAPE (sketch) — what main sets lives in one App field that fresh moves whole;
// a setting added later rides along with no new line in fresh, and None/default values carry too
pub struct Launch { autosave: Duration, no_watch: bool, waits: Option<Duration>, /* ... */ } // proposed
    new.launch = std::mem::take(&mut a.launch);    // 🟢 the one place fresh carries settings
```