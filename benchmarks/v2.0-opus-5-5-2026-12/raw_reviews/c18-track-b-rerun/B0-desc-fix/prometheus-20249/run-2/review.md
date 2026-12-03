## 🟡 Ship with care.

Nothing here blocks the merge. Finding #1 is about the new rule disagreeing with an existing one, so it is best settled before the follow-up on duration expressions. #2 is one missing test case and can go in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The new seconds-to-milliseconds rule disagrees with the one it claims to match | `promql/parser/parse.go:1218` |
| 2 | 🟡 DESIGN | The subquery range without a step has no test | `promql/parser/generated_parser.y` |

---

### 🟡 1 · The new seconds-to-milliseconds rule disagrees with the one it claims to match

`promql/parser/parse.go:1218` · The same duration gives a different range depending on how it is written. `foo[1.001]` covers 1001 ms, but `foo[(1.001)]` or `foo[1.001 * 1]` covers 1000 ms.

The diff adds the parser's conversion at `promql/parser/parse.go:1218`. It rounds to nanoseconds first and then truncates:

```go
// durationFromSeconds converts a duration literal in seconds to a time.Duration.
// The result is truncated to whole milliseconds, the resolution at which
// durations are printed and evaluated, so that the AST holds the same value
// as its String() form.
func durationFromSeconds(val float64) time.Duration {
	return time.Duration(math.Round(val * float64(time.Second))).Truncate(time.Millisecond)
}
```

Duration expressions are converted at `promql/durations.go:107`. That code truncates `val*1000` with no rounding, so any float error just below a whole millisecond drops a millisecond:

```go
	return time.Duration(duration*1000) * time.Millisecond, nil
```

I ran both formulas over 0.001–100 s in steps of 1 ms. The first differences were 1.001 (1.001s vs 1s), 1.003, 1.005, 1.007 and 1.009. On head, the parser gives `foo[1.001]` `Range=1.001s`. It leaves `foo[(1.001)]` and `foo[1.001*1]` as `RangeExpr`, and `durations.go` evaluates those to 1000 ms. That gap existed before this change. What the change adds is a second, named copy of the rule, and both its comment and the PR description say it is "the same resolution that duration expressions already get". The follow-up the description mentions (expressions below 1 ms) will have to choose between two rules that look identical but are not.

> 🔧 **Fix:** Use one conversion from seconds to a millisecond `time.Duration` for both duration literals and evaluated duration expressions, so `foo[1.001]` and `foo[(1.001)]` select the same range. Existing cases such as `foo[1.0015]` → 1001 ms should keep working.

---

### 🟡 2 · The subquery range without a step has no test

The `expr LEFT_BRACKET positive_duration_expr COLON RIGHT_BRACKET` branch in `promql/parser/generated_parser.y` now uses `durationFromSeconds`, but none of the new cases reach it. The 5 new cases fail on base and pass on head (I ran them), and none of them uses that form.

| Case | Input | Expected |
|---|---|---|
| Subquery range below a millisecond, no step | `foo[1.0015:]` | `SubqueryExpr.Range == 1001 * time.Millisecond` |

> 🔧 **Fix:** Add a test that goes red if this branch goes back to the old conversion. The existing subquery cases must keep passing.

Out of scope, but worth a look: the parser and `durations.go` each enforce the out-of-range bound for durations separately; that predates this change.
