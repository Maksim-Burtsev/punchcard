## 🟢 Ship it.

Nothing here blocks the merge. The change is small, does one thing, and has tests that fail when it is reverted.

What this change does, verified:

- [x] The grammar used to convert seconds to a duration in five places. All five now call `durationFromSeconds` (`promql/parser/parse.go:1222`). `generated_parser.y.go` differs from base only in those same lines, so it matches the grammar.
- [x] I parsed each input, printed it with `String()`, and parsed the result again on head. `foo[1.0015]` now stores `Range=1.001s` (base stored `1.0015s`), which is the value the printer emits. The `foo[1.0015] @ 10.0005`, `foo offset -1.0015` and `foo[5m:1.0015]` cases come back unchanged after the round trip.
- [x] I ran the head version of `parse_test.go` against the base code in a separate worktree. All five new cases fail there: `foo[.0001]`, `foo[5m:.0001]`, `foo[1.0015]`, `foo offset 1.0015` and `foo offset -.0001`. `TestParseExpressions` passes on head.
- [x] Duration expressions are unchanged: `foo[1.001 * 1]`, `foo[(1.001)]` and `foo[.0001 * 1]` produce the same AST and printed form as on base. That matches the scope the description sets.
- [x] The printer was not touched, even though git history often changes it together with these parser files. It already prints through `model.Duration` at millisecond resolution, so it needs no change.

Out of scope, but look at `promql/durations.go:107`. It converts with `time.Duration(duration*1000) * time.Millisecond` and does not round to nanoseconds first. So `foo[(1.001)]` evaluates to a 1000 ms range, while the literal `foo[1.001]` now gives 1001 ms. Both use millisecond resolution, but they round differently. This gap existed before this change.
