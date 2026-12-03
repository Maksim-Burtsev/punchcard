## 🟡 Ship with care.

You can merge this as it is. The one finding is that three of the six new truncation call sites have no test, and you could add those cases in this same PR.

### 🟡 1 · The subquery range and step truncation has no test

The change edits `promql/parser/generated_parser.y` (lines 704, 708 and 724) and `promql/parser/parse.go`. The new `testExpr` cases cover a few things: rejecting a too-small range or step, truncating a matrix-selector range, and truncating a positive or negative offset. No case puts a literal above one millisecond with a sub-millisecond remainder into the two subquery rules. Those rules call `durationFromSeconds` from their own sites, so changing any of the three back to `math.Round` would not show up in the new cases.

| Case | Input | Expected |
|---|---|---|
| subquery range truncated (with step) | `foo[1.0015:1m]` | `SubqueryExpr.Range == 1001ms` |
| subquery step truncated | `foo[5m:1.0015]` | `SubqueryExpr.Step == 1001ms` |
| subquery range truncated (no step) | `foo[1.0015:]` | `SubqueryExpr.Range == 1001ms` |
| too-small range in the no-step form is rejected | `foo[.0001:]` | parse error "duration must be greater than 0" at the range literal |

> 🔧 **Fix:** each subquery call site (range with step, step, and range without step) needs a parse case that fails if that site goes back to keeping nanoseconds, and the existing subquery cases should keep passing.

---

Out of scope, but worth a look: the description says this is "the same resolution" that `promql/durations.go` uses, but the two conversions round differently. The parser now rounds to the nearest nanosecond and then truncates to milliseconds. `calculateDuration` in `promql/durations.go:107` computes `time.Duration(duration*1000) * time.Millisecond`, which truncates the float directly. With the same arithmetic run standalone, `1.001` becomes 1.001s through the literal path and 1s through the expression path. So `foo[1.001]` and `foo[1.001 * 1]` select different ranges. That difference already existed before this change.

Verification: the new `TestParseExpressions` cases pass at the head commit (`go test ./promql/parser -run TestParseExpressions`). I did not run the full suite, and I did not run a revert experiment for the missing cases. The scratch worktrees have been removed.
