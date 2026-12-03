## 🟡 Ship with care.

This can merge as it is. Three of the six converted call sites change behaviour that no test covers, and those cases are worth adding to this PR.

### 🟡 1 · The subquery range and step truncation has no test

`promql/parser/generated_parser.y` sends the subquery range (both the `[r:s]` and `[r:]` forms) and the subquery step through `durationFromSeconds`. The new `testExpr` cases only check the matrix range, the offset, and the rejection of values below 1 ms. If any of the three subquery conversions were reverted on its own, none of the new cases would fail. I ran a probe on base and on head, and all three cases below change from `1.0015s` to `1.001s`:

| Case | Input | Expected |
|---|---|---|
| subquery range with step | `foo[1.0015:1m]` | `SubqueryExpr.Range == 1001 * time.Millisecond` |
| subquery range, no step | `foo[1.0015:]` | `SubqueryExpr.Range == 1001 * time.Millisecond` |
| subquery step | `foo[5m:1.0015]` | `SubqueryExpr.Step == 1001 * time.Millisecond` |

> 🔧 **Fix:** add a test for each row that fails when that call site goes back to nanosecond rounding. The existing subquery parse cases must keep passing.

---

Out of scope, but look at `promql/durations.go:107`. It converts evaluated duration expressions with `time.Duration(duration*1000) * time.Millisecond`, which truncates the float milliseconds directly. That conversion and the parser's literal conversion use the same millisecond resolution but round differently. I ran both on base and on head with the same result: `foo[1.001]` selects 1.001s, while `foo[1.001 * 1]` selects 1s. The difference was there before this PR.
