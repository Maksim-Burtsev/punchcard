## 🟡 Ship with care.

Nothing here blocks the merge. #1 and #2 are worth fixing in this PR because they are small, but either one can wait for a follow-up.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The parser's new seconds-to-duration rule disagrees with the copy used for duration expressions, so adding parentheses changes the value | `promql/parser/parse.go:1222` |
| 2 | 🟡 DESIGN | The subquery truncation and the round-trip goal have no test | `promql/parser/parse_test.go` |

---

### 🟡 1 · The parser's new seconds-to-duration rule disagrees with the copy used for duration expressions, so adding parentheses changes the value

`promql/parser/parse.go:1222` · Anyone who writes the same duration with and without parentheses gets two different ranges and offsets. This contradicts the PR's statement that literals now match "the same resolution that duration expressions already get in `promql/durations.go`."

The diff adds one rule for literals: round to nanoseconds first, then truncate to milliseconds.

```go
func durationFromSeconds(val float64) time.Duration {
	return time.Duration(math.Round(val * float64(time.Second))).Truncate(time.Millisecond) // ← rounds before truncating
}
```

Duration expressions go through a separate copy of the same rule, `calculateDuration` at `promql/durations.go:107`. That copy truncates the float directly, without rounding first:

```go
	return time.Duration(duration*1000) * time.Millisecond, nil // ← 1.001*1000 = 1000.999… → 1000ms
```

I parsed each query at this PR's head and ran the engine's `durationVisitor` over it. A parenthesized literal, which the grammar wraps in a `DurationExpr`, loses a millisecond. That happens even for a `1s1ms` token:

```
foo[1s1ms] Range 1.001s String foo[1s1ms] <nil>
foo[(1s1ms)] Range 1s String foo[(1s)] <nil>
foo[1.001] Range 1.001s String foo[1s1ms] <nil>
foo[(1.001)] Range 1s String foo[(1.001)] <nil>
foo offset 1.001 Offset 1.001s String foo offset 1s1ms <nil>
foo offset (1.001) Offset 1s String foo offset (1.001) <nil>
```

The evaluator's rounding is older than this PR. What this PR adds is a named, documented parser rule that claims to match the evaluator. Without it, the codebase now holds two copies of the millisecond-resolution rule, and they give different answers. The next person to fix one copy will not know the other one exists.

> 🔧 **Fix:** convert seconds to a duration with one rule, shared by literals and evaluated duration expressions, so that `foo[x]` and `foo[(x)]` always get the same `Range`/`Offset`. The test cases this PR adds must keep their current values (`1.0015` → 1001ms, `.0001` rejected).

---

### 🟡 2 · The subquery truncation and the round-trip goal have no test

The changes are in `promql/parser/generated_parser.y` (subquery rules) and `promql/parser/parse.go`. No test in the diff covers these cases:

| Case | Input | Expected |
|---|---|---|
| Subquery range literal is truncated | `foo[1.0015:1m]` | `SubqueryExpr.Range == 1001ms` |
| Subquery step literal is truncated | `foo[5m:1.0015]` | `SubqueryExpr.Step == 1001ms` |
| Subquery with no step, range literal is truncated | `foo[1.0015:]` | `SubqueryExpr.Range == 1001ms` |
| Round trip, which is the PR's stated goal | each new `testExpr` input that parses | `ParseExpr(expr.String())` gives the same AST |

The new `foo[5m:.0001]` case only reaches the `positive_duration_expr` check. It never reaches the `rangeNl`/`stepNl` assignments in `subquery_expr`, and `TestParseExpressions` never calls `String()`.

> 🔧 **Fix:** each row needs a test that fails when the matching line in the grammar is reverted. The existing `testExpr` cases must keep passing.

---

Out of scope, since the PR already says so: an evaluated duration expression below 1ms, such as `foo[(0.0001)]`, is still accepted and runs with a 0 range. I confirmed that at head.

I skipped the regenerated `generated_parser.y.go` because it is generated code.
