I wrote the verify review to `<bench>/runs/c19-verify-smoke/case-b-r2-c-spiral/_work/verify-out.md` (round 2/2), and the probes to `verify-out-probes/` next to it. The history was not rewritten and the base did not move, so the fix delta is just `0d29ec2..b7ad2c1`.

I ran only the 38 preview tests (all pass) and three probe tests in throwaway worktrees, not the full suite. The scratch worktrees are removed, and the repo is left as it was. The file also holds the hidden round marker and the earlier cards #2–#9 word for word in a folded block. The in-conversation render is below.

---

## 🔴 Wrong shape. Stop patching `c` in the preview.

The source-cursor rewrite fixes #2, but #1's own rows now cause #2's damage. From the blank row above a changed list item, `c` says "last hunk of the review" and marks the file viewed without ever landing on the change. This is the third mechanism for the same rule. Two verify rounds are spent, so a human decides what to do next.

Verify 2/2 · `0d29ec2` → `b7ad2c1` · base `eeec6fe`

| # | finding | now |
|---|---|---|
| 1 | 🔴 `c` stops for good on a row drawn for no line of its own | ❌ still open — `c` no longer stops, but from a table's top border it skips the header's hunk under it: `┌───┐` (line 2, `hunk 1/2`) → `c` → `│ 2 │` (line 4). The jump half holds: `a_jump_shows_the_row_of_its_line` passes |
| 2 | 🔴 `c` skips a footnote's hunk when the row above owns lines past it | ✅ fixed — on the review's footnote-then-references file, `c` from `Body![1]!` lands on `[1] New.` (line 2, `hunk 2/2`) before "last hunk of the review". Sibling: with two changed footnotes apart, then references, `c` visits `[1] New.` (line 2) and `[2] Too.` (line 4) in turn |
| 3 | 🟡 Rows drawn for no line count hunks from a place they are not drawn at | ❌ still open — from the rule under `# New` the count stays `hunk 1/2` and `c` goes down to `Text!`. A table's top border still counts the header's hunk below it (`hunk 1/2` on `┌───┐`) |
| 4 | 🟡 Footnotes are drawn at the end, but `c` and the count go in source order | ➖ deferred (DESIGN) — the fix commit walks footnotes in source order by choice; `c` from `[1] New.` at the bottom still goes up to `More!` |
| 5 | 🟡 In a review, deleted lines are still marked wrongly in two cases | ➖ deferred (DESIGN) |
| 6 | 🟡 The key stats count the keys the preview refused | ➖ deferred (DESIGN) |
| 7 | 🟡 A block that cites a file by name gets another grammar than the file | ➖ deferred (DESIGN) |
| 8 | 🟡 The rule under a heading moves to the heading when a resize wraps the heading anew | ➖ deferred (DESIGN) |
| 9 | 🟡 Several behaviours can be reverted with the suite still green | ➖ deferred (DESIGN) — the fix adds tests for the new walk, and all 38 preview tests pass at `b7ad2c1`. Its rows for the removed `cursor_lines` no longer apply, and the other rows were not re-run |
| 10 | 🔴 `c` from the blank row above a changed line marks the file viewed without landing on it | ❌ new |

### 🔴 10 · `c` from the blank row above a changed line marks the file viewed without landing on it

`src/markdown.rs:817` · Say a reviewer reaches the blank row between a paragraph and the list right under it, or between a code block and the paragraph right under it, by `}` or Down. With the hunk on the line below that blank row, `c` ends the file. It says "last hunk of the review" and records the file as viewed, and the changed row is never visited. This is the damage #2 reported, now caused by #1's rows. #2's fix asks `c` to step past only the lines a row stands for, and the blank row stands for none.

The layout gives that blank row the position of the next block's first line, at `src/markdown.rs:817`:

```rust
                // No blank line stands between the blocks: the blank row goes to the next one.
                _ => {
                    self.push(String::new(), Vec::new(), (l, 0), Kind::Gap);   // ← the changed line's own position
                    self.shows_nothing();
```

The fix delta has a row-wise move set the source cursor from that position, at `src/app/preview.rs:201`:

```rust
        let src = p.doc.rows[to].src;
        (self.line, self.col) = self.clamp_pos(src);   // ← on the blank row, self.line is the changed line
```

So `c` looks only past that line, finds nothing, and falls through to marking the file viewed, at `src/app/review.rs:40`:

```rust
        let here = if dir > 0 {
            self.diff.hunks.iter().find(|&&h| h > self.line)   // ← the hunk on self.line counts as already visited
```

The same probe ran at both heads. The reviewer pressed Down to the blank row, then `c`:

```text
# 0d29ec2
[list] start row "" line 1 | hunk 0/1  file 1/1 | viewed []
[list] c -> row "" line 1 | hunk 0/1  file 1/1 | "" | viewed []
# b7ad2c1
[list] start row "" line 1 | hunk 1/1  file 1/1 | viewed []
[list] c -> row "" line 1 | hunk 1/1  file 1/1 | "last hunk of the review" | viewed ["doc.md"]
[code] c -> row "" line 3 | hunk 1/1  file 1/1 | "last hunk of the review" | viewed ["doc.md"]
```

At `0d29ec2`, `cursor_lines` stopped `c` for good on these rows (#1) and skipped the footnote's hunk (#2). At `b7ad2c1`, the source cursor fixes the footnote, and the skip moves to #1's rows. Each mechanism fixes the case it was built for and breaks the other one.

> 🔧 **Fix:** stop patching `hunk()` and the row-to-cursor mapping. The invariant is that `c`, `C`, the count and "viewed" go in the order the preview draws its rows, and no hunk counts as reached until the cursor row shows or owns its line. That needs a different mechanism, decided by a human. The walks the new tests pin must keep working.

---

### 🔴 1 · `c` stops for good on a row drawn for no line of its own

`src/markdown.rs:968` · `c` no longer stops on a table's top border, but it now steps over the hunk on the header drawn right under it. The header row is never visited, and the count on the border already counts the header's hunk.

The top border still takes the header's own position, at `src/markdown.rs:968`:

```rust
        let top = border("\u{250c}", "\u{252c}", "\u{2510}");
        let len = top.len();
        self.push(top, vec![(line, 0..len)], (first, 0), Kind::Text);   // ← the header's line, column 0
        self.shows_nothing();
```

The probe changed the header and the body row, pressed Down to the border, then `c` twice:

```text
[table-top] hunks [2, 4]
[table-top] start row "┌───┐" line 2 | hunk 1/2  file 1/1
[table-top] c -> row "│ 2 │" line 4 | hunk 2/2  file 1/1 | message ""
[table-top] c -> row "│ 2 │" line 4 | hunk 2/2  file 1/1 | message "last hunk of the review"
```

The fix's new test of this row, `c_from_a_row_drawn_for_no_line_goes_on`, changes `Intro` and `| 2 |` and leaves the header's line unchanged.

> 🔧 **Fix:** let a jump always look the row up again, and let a row drawn for no line stand after the row above it, where it is drawn.

---

Not part of this verify: the earlier review's out-of-scope notes (paging with the tree focused, the code text kept twice after a resize, layout time for a heavily styled line) sit on code the fix delta left alone.

Probes: verify-out-probes/ — each file names its finding and how to run it.

Next: stop — hand to a human.
