## 🟡 Ship with care.

Nothing here blocks the merge. #1 is worth fixing in this PR, because the same seconds value still produces two different durations depending on whether it is written in parentheses. #2 is a small gap in the tests.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The new millisecond rule disagrees with the one `durations.go` already uses | `promql/parser/parse.go:1222` |
| 2 | 🟡 DESIGN | The subquery-range truncation has no test | `promql/parser/generated_parser.y` |

---

### 🟡 1 · The new millisecond rule disagrees with the one `durations.go` already uses

`promql/parser/parse.go:1222` · A user who writes `foo[1.001]` gets a 1.001s range, but `foo[(1.001)]` gets 1s. Both forms are literals with the same value, and they now go through two different seconds-to-duration rules.

The diff adds the parser's rule in `durationFromSeconds` at `promql/parser/parse.go:1222`. It rounds to nanoseconds first and then truncates:

```go
func durationFromSeconds(val float64) time.Duration {
	return time.Duration(math.Round(val * float64(time.Second))).Truncate(time.Millisecond) // ← round, then truncate
}
```

A parenthesised literal does not go through this function. The parser wraps it in a `DurationExpr`, and `calculateDuration` evaluates it at `promql/durations.go:107`. That path truncates the raw float times 1000, with no rounding step:

```go
	return time.Duration(duration*1000) * time.Millisecond, nil // ← 1.001*1000 = 1000.999… → 1000ms
```

I parsed both forms on head and ran `durationVisitor` over each result in a throwaway worktree:

```
foo[1.001]           String=foo[1s1ms]       Range=1.001s
foo[(1.001)]         String=foo[(1.001)]     Range=1s
foo[1.001 * 1]       String=foo[1.001 * 1]   Range=1s
```

The description says this is "the same resolution that duration expressions already get in `promql/durations.go`". The resolution is the same, but the rounding rule is not. So the rule for turning a seconds literal into a duration now lives in two places, and the two copies disagree on ordinary inputs such as `1.001`. The PR exists to make different spellings of the same query agree, and this is the same kind of mismatch it leaves in place.

> 🔧 **Fix:** Keep one owner for the seconds-to-millisecond conversion, used by both the parser literal path and the duration-expression evaluator. Then `foo[1.001]`, `foo[(1.001)]` and `foo offset (2.003)` resolve to the same duration as their bare-literal forms, and the new `TestParseExpressions` cases keep passing.

---

### 🟡 2 · The subquery-range truncation has no test

`promql/parser/generated_parser.y` now truncates in six grammar actions. The new cases cover the matrix range, offset, the step-rejection check and the range-rejection check. No case reaches these two paths:

| Case | Input | Expected |
|---|---|---|
| subquery range with step, sub-ms fraction | `foo[1.0015:1m]` | `SubqueryExpr.Range == 1001ms` |
| subquery range without step, sub-ms fraction | `foo[1.0015:]` | `SubqueryExpr.Range == 1001ms`, `Step == 0` |

> 🔧 **Fix:** Each row needs a `testExpr` case that fails when the grammar change is reverted. The existing subquery cases must keep passing.
