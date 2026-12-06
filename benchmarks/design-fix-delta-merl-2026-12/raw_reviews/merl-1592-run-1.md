## 🟡 Right shape, notes #1…#2.

These are non-blocking: run `/punchcard` now, and fold both notes in if `notes.rs` gets touched again.

| # | Severity | Issue | Location |
|---|---|---|---|
| 1 | 🟡 **NOTE** | Placement memory is keyed on note text that placement never reads, so edits must hand-migrate it | `src/app/notes.rs:1115` |
| 2 | 🟡 **NOTE** | Remembered base line depends on callers running `refresh_diff` before resolve | `src/app/review.rs:18` |

---

### 🟡 1 · Placement memory is keyed on note text that placement never reads, so edits must hand-migrate it

`last_seen` is keyed by `note_id`, which includes `n.text`, but `note_place`/`note_kept` only read the anchor fields (`path`, `last`, `quote`), so every path that changes the text needs a second door to carry the memory over (*John Ousterhout, A Philosophy of Software Design*; *Steve McConnell, Code Complete*):

```rust
// 🔴 NOW IN PR — src/app/notes.rs:335 (note_id, the only key of last_seen)
fn note_id(n: &Note) -> String {
    format!(
        "{}:{}-{}\n{}\n{}",
        n.path.display(),
        n.first,
        n.last,
        n.quote.join("\n"),
        n.text                                  // ← placement never reads text
// 🔴 NOW IN PR — src/app/notes.rs:1115 (apply_note)
        if let (Some(f), Some(t)) = (from, to)
            && let Some(seen) = self.notes.last_seen.remove(&note_id(f))
        {
            self.notes.last_seen.insert(note_id(t), seen);  // ← hand-migration on text edit
        }
```

```rust
// 🟢 TARGET SHAPE (sketch) — key the memory on what placement reads; text edits keep it untouched:
fn anchor_id(n: &Note) -> String {             // proposed; replaces note_id for last_seen
    // ... path, first, last, quote — no text
}
// apply_note: the last_seen remove/insert block is deleted
```

---

### 🟡 2 · Remembered base line depends on callers running `refresh_diff` before resolve

`notes_resolve` now writes a base line into `last_seen` that persists and later wins ties, so it is only correct if the diff is fresh. The fix enforces that by reordering one caller; `open.rs` repeats the same refresh-then-resolve sequence by hand (*John Ousterhout, A Philosophy of Software Design*; *David Farley, Modern Software Engineering*):

```rust
// 🔴 NOW IN PR — src/app/review.rs:18 (start_review)
        self.refresh_diff();
        self.notes_sync();                     // ← correct only because of this order
// 🔴 NOW IN PR — src/app/open.rs:66 (open path, same pairing by hand)
                    self.refresh_diff();
                    if self.notes.on {
                        self.notes_resolve();  // ← second caller repeating the order
                    }
```

```rust
// 🟢 TARGET SHAPE (sketch) — one door: a fresh diff always re-resolves notes; callers keep one call
pub(super) fn refresh_diff(&mut self) {
    // ... existing diff/base computation
    if self.notes.on { self.notes_resolve(); }  // 🟢 must replace both callers' manual pairing
}
```