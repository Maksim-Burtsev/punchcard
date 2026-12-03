## 🟡 Ship with care.

Nothing here blocks the merge. #1 should be fixed in this PR, because it puts the rule "a seconds value becomes whole milliseconds" in a second place, and the two versions already give different answers for ordinary values. #2 lists a few literal paths that no test covers.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The new conversion disagrees with `durations.go`, so `foo[1.001]` and `foo[(1.001)]` select different windows | `promql/parser/parse.go:1222` |
| 2 | 🟡 DESIGN | The subquery range literal paths have no test | `promql/parser/generated_parser.y` |

---

### 🟡 1 · The new conversion disagrees with `durations.go`, so `foo[1.001]` and `foo[(1.001)]` select different windows

`promql/parser/parse.go:1222` · Users who write a duration in parentheses, or with arithmetic, get a different range or offset than for the same number written bare. The PR says the two paths now share one resolution, but they don't.

The diff adds the parser's conversion at `promql/parser/parse.go:1222`. It rounds to nanoseconds, then truncates to milliseconds:

```go
func durationFromSeconds(val float64) time.Duration {
	return time.Duration(math.Round(val * float64(time.Second))).Truncate(time.Millisecond) // ← round, then truncate
}
```

Duration expressions are converted later, in `calculateDuration` at `promql/durations.go:107`. That code truncates the float product directly, without rounding first:

```go
	return time.Duration(duration*1000) * time.Millisecond, nil // ← 1.001*1000 = 1000.999… → 1000ms
```

I ran both spellings through `ParseExpr` and then the engine's `durationVisitor` at the PR head:

```text
foo[1.001]           Range=1.001s
foo[(1.001)]         Range=1s
foo offset 1.003     OriginalOffset=1.003s
foo offset (1.003)   OriginalOffset=1.002s
```

I also compared the two formulas over every three-decimal literal: they disagree on 1.001, 1.003, 1.005, 1.007, 1.009 and more. This gap existed before the PR. What the PR adds is a second, separately written copy of the millisecond rule, and a description saying the copies match. The next person who changes either one has nothing that tells them the other exists.

> 🔧 **Fix:** Use one conversion from seconds to milliseconds for both parser literals and evaluated duration expressions, so that `foo[x]` and `foo[(x)]` always resolve to the same duration. The new round-trip cases must keep passing.

---

### 🟡 2 · The subquery range literal paths have no test

The PR changes four conversion sites in `promql/parser/generated_parser.y`. The new tests reach the matrix range, the vector offset and the step's zero check. No test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| subquery range is truncated | `foo[1.0015:1m]` | `SubqueryExpr.Range == 1001ms` |
| subquery range with no step is truncated | `foo[1.0015:]` | `SubqueryExpr.Range == 1001ms` |
| subquery step below 1 ms is truncated, not just rejected at 0 | `foo[5m:1.0015]` | `SubqueryExpr.Step == 1001ms` |
| subquery offset is truncated | `foo[5m:1m] offset 1.0015` | `OriginalOffset == 1001ms` |

> 🔧 **Fix:** Each row needs a `testExpr` case that fails when its line in the grammar is reverted. The existing matrix and offset cases must keep passing.
