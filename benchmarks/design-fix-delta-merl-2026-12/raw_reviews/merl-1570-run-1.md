## 🟢 Right shape.

This is ready for `/punchcard`. The fix merges two centring flags into a single `Center` value, and both the stepping path and the whole-change path now use one `fits` rule.

| # | Check | Assessment | Location |
|---|---|---|---|
| 1 | 🟢 **HOME** | The `center: bool` + `whole_hunk: bool` pair is now one `Center` enum (`Off`, `Cursor`, `WholeHunk`). Every assignment therefore sets both pieces of information at once, and nothing in `src/` still uses a `whole_hunk` field. | `src/app/mod.rs:330` |
| 2 | 🟢 **HOME** | The "can this change be drawn whole?" test lives in one private `fits` helper built on the existing `fit_top`. `tall_hunk_rows` uses its negation and `show_whole_hunk` uses it directly, so the two paths can't apply different rules. | `src/app/review.rs:283` |
| 3 | 🟢 **LAYER** | `clamp_scroll` handles the three kinds of centring request with one `match`. The whole-change scroll stays in the review module (`show_whole_hunk`) and reuses `fit_top` from the scroll module instead of adding its own pinned-row arithmetic. | `src/app/scroll.rs:30` |
| 4 | 🟢 **SCOPE** | `drawn_aside` and the missed-shortcut `Spot` each save one `center` field again, so no separate copy of the flag is kept. The test changes only pull repo setup out into `feature_repo` and `numbered`. | `src/app/missed.rs:92` |

```rust
// 🟢 IN PR — src/app/review.rs:283 (one fit rule shared by stepping and whole-change scroll)
fn fits(&self, rows: &[((usize, usize), TextLine)]) -> bool {
    match (rows.first(), rows.last()) {
        (Some(first), Some(last)) => self.fit_top(first.0, last.0) == first.0,
        _ => true,
    }
}
```