## 🟢 Right shape.

Ready for `/punchcard`. This fix delta moves each note's remembered place out of the per-frame `here` index and into a per-note memory keyed by note id. The rest stays inside `notes.rs` and the review's start-up order.

| # | Check | Assessment | Location |
|---|---|---|---|
| 1 | 🟢 **HOME** | A note's last place, dim flag and base line now live only in `last_seen`, keyed by `note_id`. The `was` map rebuilt from `notes.here` by list index is deleted, and `here` is a per-frame output again. | `src/app/notes.rs:585` |
| 2 | 🟢 **DOOR** | `apply_note` is where merl edits, undoes and redoes a note, and it is the one place that moves the memory from the old note id to the new one. Replies are kept outside `note_id`, so a reply does not change the key. | `src/app/notes.rs:1116` |
| 3 | 🟢 **LAYER** | The new fallback (a line that reads the quote exactly wins before the top of the file) sits inside `note_place`'s existing tier chain. No caller or generic layer branches on it. | `src/app/notes.rs:494` |
| 4 | 🟢 **SCOPE** | The bitset `Sums` stays private to `notes.rs`, and the commit gives a measured before/after (1.8 s → 0.15 s on 5,000 hunks). The tuple aliases follow the repo's existing `type X = (...)` habit (`src/app/cpp.rs:10`, `src/web.rs:230`). | `src/app/notes.rs:397` |

```rust
// 🟢 IN PR — src/app/notes.rs:585 (one per-note memory replaces the index-keyed `was` map)
            let old = self.notes.last_seen.get(&id).copied();
            let place = match old {
                Some((at, stale, base)) if self.dirty => {
                    let (at, stale) = self.note_kept(n, (at, stale));
                    Some((at, stale, base))
                }
```

I looked at three other possible issues and none was worth a finding:
- **Hand-rolled bitset:** `Cargo.toml` has no bitset crate to reuse, and the speed-up is measured.
- **Positional tuple aliases:** the repo already uses this pattern elsewhere.
- **Call order in `start_review`:** it now runs `refresh_diff` before `notes_sync` (`src/app/review.rs:18`). That is one call site, not a new rule other callers have to follow.