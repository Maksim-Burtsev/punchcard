## 🟡 Ship with care.

Nothing here blocks the merge. #1 is a correction to a claim in the PR description, plus a second copy of the millisecond rule worth merging into one. #2 is three missing test cases. Both could go into this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The new literal conversion disagrees with the duration-expression conversion it claims to match | `promql/parser/parse.go:1222` |
| 2 | 🟡 DESIGN | Subquery range and non-zero step truncation have no test | `promql/parser/generated_parser.y` |

---

### 🟡 1 · The new literal conversion disagrees with the duration-expression conversion it claims to match

`promql/parser/parse.go:1222` · Wrapping a literal in parentheses changes how many milliseconds a query selects, and the rule that turns seconds into milliseconds now lives in two places.

The description says the new helper gives literals "the same resolution that duration expressions already get in `promql/durations.go`". The resolution is the same, but the arithmetic is not. The diff's helper rounds to nanoseconds and then truncates:

```go
func durationFromSeconds(val float64) time.Duration {
	return time.Duration(math.Round(val * float64(time.Second))).Truncate(time.Millisecond)
}
```

The duration-expression path at `promql/durations.go:107` truncates the float directly, so float error drops a millisecond:

```go
	return time.Duration(duration*1000) * time.Millisecond, nil
```

I parsed these queries and then ran the package's own `durationVisitor` over them, in a throwaway worktree at head:

```
foo[1.001]           Range=1.001s
foo[(1.001)]         Range=1s
foo offset 1.003     OriginalOffset=1.003s
foo offset (1.003)   OriginalOffset=1.002s
```

Literals already rounded to nanoseconds on base, so this gap is older than the PR. What the PR adds is a second, independent way to quantize to milliseconds, written down as matching the first when it does not. The next change to duration resolution now has to find both, and they already disagree.

> 🔧 **Fix:** A number of seconds should become the same `time.Duration` whether it is written as a literal or inside a duration expression, with one owner for that rule. Every case in the new `testExpr` entries must keep its current result. Alternatively, correct the parity claim in the description and accept the gap knowingly.

---

### 🟡 2 · Subquery range and non-zero step truncation have no test

`promql/parser/generated_parser.y` changes six conversion sites. The new tests cover the matrix range, offset, and the zero-step rejection, but no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| subquery range with a step, below 1 ms resolution | `foo[1.0015:1m]` | `SubqueryExpr.Range == 1001ms` |
| subquery range without a step | `foo[1.0015:]` | `SubqueryExpr.Range == 1001ms` |
| subquery step that truncates but stays non-zero | `foo[5m:1.0015]` | `SubqueryExpr.Step == 1001ms` |

> 🔧 **Fix:** Each row should have a `testExpr` case that goes red when its conversion line is reverted to the old nanosecond-rounding form. The existing subquery cases must keep passing.
