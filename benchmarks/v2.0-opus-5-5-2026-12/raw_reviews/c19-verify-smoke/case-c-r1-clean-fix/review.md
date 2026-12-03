Both blockers from the earlier review are fixed. Each fix's test goes red when its fix is reverted, and each one also holds for a second input I chose before reading the patch. The verdict is **✅ Verified. Ship.**, and the verify review is in `verify-out.md`.

- **Review written to:** `<bench>/runs/c19-verify-smoke/case-c-r1-clean-fix/_work/verify-out.md`. It is round 1 of 2, and the earlier cards are kept in a folded block for the next round.
- **Probes:** `verify-out-probes/siblings_1_2.rs`. It holds the two sibling tests, with the sha they ran against and how to run them.
- **What ran:** only the new tests, my two sibling tests, and the 32-test preview module. The full test suite was not run, nothing was posted, and there was no network access.
- **Cleanup:** the scratch worktrees were removed, and your repository has the same worktree list and a clean status.

## ✅ Verified. Ship.

Both blockers are fixed and proven: each fix's test goes red with the fix reverted, and a sibling input the patch was not built around holds too. #3 to #8 are non-blocking and left as they were.

Verify 1/2 · `6b2f767` → `0c6b863` · base `eeec6fe`

| # | finding | now |
|---|---|---|
| 1 | 🔴 `p` can freeze merl on a file whose diff the review list has not caught up with | ✅ fixed — `p_past_the_last_line_of_a_file_the_list_lags_returns` (the review's probe: list kept from before the file shrank, Ctrl+R, Down ×70, `p`) returns on `Kept.` at `0c6b863`, and times out after 20 s with the `cur < top` bound in `toggle_preview` reverted; sibling: wrap off and PgDn onto the deleted lines (`top_line` 3 of 3 lines, `top_row` 53), then `p`, returns rendered, and times out with the bound reverted |
| 2 | 🔴 A rendered file that joins and leaves the review comes back rendered by itself, in edit mode too | ✅ fixed — `a_file_that_joins_the_review_leaves_the_preview_for_good` (the review's probe: rendered, joins, Enter, leaves) ends `(Edit, previewing=false)` and is red at `joined: source` with `src/app/review.rs` reverted to `6b2f767`; sibling: a rendered `notes.md` joins and leaves while not open, while the open rendered file stays rendered, and reopening it with Enter gives `(Edit, false)`; with `review.rs` reverted it reopens rendered |
| 3 | 🟡 A new layout can put the cursor on a row that does not show its line | ➖ deferred (DESIGN) |
| 4 | 🟡 A jump that goes nowhere, or fails, still moves the cursor row | ➖ deferred (DESIGN) |
| 5 | 🟡 With the tree focused, Page and Ctrl+Home / Ctrl+End move the preview | ➖ deferred (DESIGN) |
| 6 | 🟡 The key stats count the keys the preview refused, and cited file names lose their grammar | ➖ deferred (DESIGN) |
| 7 | 🔵 Outside `--review` too, the preview no longer marks the lines changed against the index | ➖ deferred (QUESTION) |
| 8 | 🟡 Three rules of the last commit have no test that goes red | ➖ deferred (DESIGN) |

The fix delta (`src/app/preview.rs`, `src/app/review.rs`, `src/app/tests/preview.rs`) broke nothing that was traced. `previewing()` dropped its review check, and the guarantee that a review file never shows rendered now rests on `p` refusing it plus `review_refreshed` clearing `previewed`. The review is set only by `start_review` at launch and replaced only in `review_refreshed`, so nothing else can break that guarantee. The 32 tests of `app::tests::preview` pass at `0c6b863`, including the reworked `md_review` fixture.

Not part of this verify: the bound sits at the one `p` call site, so `rows_between` still never ends when one end lies past the text, and the next caller that passes such an end will hang again; a cursor above the pane now puts the preview row at the top instead of the bottom.

Probes: verify-out-probes/ — each file names its finding and how to run it.

Next: merge.
