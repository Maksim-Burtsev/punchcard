## 🟢 Right shape.

This is ready for `/punchcard`. The two scroll flags are now one `Center` request, and both the stepping check and the whole-change check use the same `fits` rule, which goes through `fit_top`.

| # | Check | Assessment | Location |
|---|---|---|---|
| 1 | 🟢 **HOME** | The `center: bool` and `whole_hunk: bool` pair on `App`, `Spot` and `drawn_aside` is now a single `Center` enum, so the state "whole hunk without centring" can no longer be written. | `src/app/mod.rs:330` |
| 2 | 🟢 **HOME** | `tall_hunk_rows` (used for stepping) and `show_whole_hunk` (used for drawing the whole change) share one private `fits`. It goes through the same `fit_top` that already accounts for pinned rows, which removes the separate `rows.len() > view_h` count. | `src/app/review.rs:283` |
| 3 | 🟢 **LAYER** | `clamp_scroll` is still the only place that reads and clears the scroll request. `stand_on` only sets `Center::WholeHunk`, and `jump_to_hunk` falls back to `Center::Cursor` only when it lands in a different file. | `src/app/scroll.rs:30` |
| 4 | 🟢 **SCOPE** | The diff does one job: how scrolling is requested and when a change fits. The test changes only pull the shared git-repo setup out into `feature_repo` and add a test for the case where pinned declarations stop a change from fitting. | `src/app/tests/review.rs:2949` |

```rust
// 🟢 IN PR — src/app/review.rs:283 (one fit rule for both stepping and drawing whole)
fn fits(&self, rows: &[((usize, usize), TextLine)]) -> bool {
    match (rows.first(), rows.last()) {
        (Some(first), Some(last)) => self.fit_top(first.0, last.0) == first.0,
        _ => true,
    }
}
```