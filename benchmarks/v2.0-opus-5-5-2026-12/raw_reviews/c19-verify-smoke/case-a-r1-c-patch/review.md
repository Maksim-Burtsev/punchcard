I wrote the verify to `<bench>/runs/c19-verify-smoke/case-a-r1-c-patch/_work/verify-out.md`. The file starts with the marker `1/2 sha=0d29ec2… base=eeec6fe…` and folds the earlier cards in at the end. The probe for #1 is in `verify-out-probes/`. The scratch worktrees have been removed. The user's repo is unchanged, nothing was posted, and I didn't run the full test suite.

## 🟠 Ship after #1.

#2 is fixed and proven, but #1 still blocks: from a table's top border, `c` onto a hunk on the header row now never moves, so the file is never marked viewed; #3 to #7 are untouched and do not block.

Verify 1/2 · `fb838ae` → `0d29ec2` · base `eeec6fe`

| # | finding | now |
|---|---|---|
| 1 | 🔴 `c` and `C` stop for good on a hunk the cursor row only owns | ❌ still open — the review's reference-definition repro now leaves the file at `0d29ec2` (`last hunk of the review`, viewed 1), but its second input, `c` from a table's top border onto a hunk on the header row, stays on the border press after press with the file never viewed |
| 2 | 🟡 Which hunk the cursor is on is decided three ways | ✅ fixed — `the_hunk_count_and_the_watch_agree_with_c` passes at `0d29ec2` and fails with `src/app/{preview,review,missed}.rs` back at `fb838ae` (`"hunk 1/2  file 1/2"` for `"hunk 2/2  file 1/2"`); `c`, the status bar and the `o` watch all read `cursor_lines`; sibling: the other `c` predictor, the arrow-run watch at `src/app/missed.rs:258`, judges no run in the preview (a Down onto the next hunk's row counted nothing), so it never disagrees with the row rule |
| 3 | 🟡 In a review, deleted lines are still marked wrongly in two cases | ➖ deferred (DESIGN) — the fix delta does not touch it |
| 4 | 🟡 The key stats count the keys the preview refused | ➖ deferred (DESIGN) — the fix delta does not touch it |
| 5 | 🟡 A block that cites a file by name gets another grammar than the file | ➖ deferred (DESIGN) — the fix delta does not touch it |
| 6 | 🟡 The rule under a heading moves to the heading when a resize wraps the heading anew | ➖ deferred (DESIGN) — the fix delta does not touch it |
| 7 | 🟡 Several behaviours of the last round can be reverted with the suite still green | ➖ deferred (DESIGN) — the fix delta adds no case for any of them |

### 🔴 1 · `c` and `C` stop for good on a hunk the cursor row only owns

`src/app/preview.rs:232` · A reviewer who reaches a table's top border and presses `c` onto a change in the header row never gets past it: every `c` leaves the cursor on the border, and the file is never marked viewed.

A row drawn for no line stands for an empty range at its own line, in `cursor_lines` at `src/app/preview.rs:232`:

```rust
        let shown = match (r.lines.is_empty(), r.src) {
            (false, _) => r.lines.clone(),
            (true, (l, usize::MAX)) => l + 1..l + 1,
            (true, (l, _)) => l..l,   // ← the top border at (2, 0) stands for 2..2
        };
```

`c` then takes the first hunk at or past that range's end, at `src/app/review.rs:43`, which is the hunk on line 2, and jumps to line 2, column 0, where the cursor already is:

```rust
            self.diff.hunks.iter().find(|&&h| h >= at.end)
```

The cursor has not moved, so the preview keeps the row it had, at `src/app/preview.rs:81`:

```rust
                if p.at == pos {
                    return false;   // ← the border stays the cursor row
                }
```

The review's own second input, run at both heads (`Top.` → `Top!` and `h` → `H` in a two-row table, Down twice onto the border, then `c` twice), printed this. At `fb838ae` `c` skipped the header's hunk; at `0d29ec2` it no longer moves at all:

```text
# fb838ae
[p1-table2] v: row "┌───┬───┐" line 2 msg "" viewed 0
[p1-table2] c: row "┌───┬───┐" line 2 msg "last hunk of the review" viewed 1
[p1-table2] c: row "┌───┬───┐" line 2 msg "last hunk of the review" viewed 1
# 0d29ec2
[table-border] v: row "┌───┬───┐" line 2 msg "" viewed 0
[table-border] c: row "┌───┬───┐" line 2 msg "" viewed 0
[table-border] c: row "┌───┬───┐" line 2 msg "" viewed 0
```

The siblings run beside it held: `c` and `C` over a changed line after a footnote, and `C` onto a reference definition above the first row, which the row below owns.

> 🔧 **Fix:** let `c` and `C` step past exactly the lines the cursor row stands for, the lines `row_at` finds it by, owned ones included.

Not part of this verify: `c` now reads the preview as last drawn instead of laying it out again first, so a key that reaches `hunk()` before a redraw works from the old layout.

Probes: verify-out-probes/ — each file names its finding and how to run it.

Next: fix #1, then verify (1 of 2 left).
