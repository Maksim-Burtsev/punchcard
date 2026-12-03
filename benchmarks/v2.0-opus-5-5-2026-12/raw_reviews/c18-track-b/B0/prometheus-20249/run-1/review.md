## 🟡 Ship with care.

You can merge this as is. Its one finding doesn't block, but it's worth fixing in this PR: there are now two ways to convert seconds into a duration, and they give different answers for the same number.

### 🟡 1 · Duration literals and duration expressions now round the same number differently

`promql/parser/parse.go:1222` · Anyone who writes `foo[1.001]` and `foo[1.001 * 1]` gets two different ranges, even though the PR says literals now match duration expressions.

The diff adds a seconds-to-duration conversion in the parser. It rounds to nanoseconds first, then truncates to milliseconds:

```go
func durationFromSeconds(val float64) time.Duration {
	return time.Duration(math.Round(val * float64(time.Second))).Truncate(time.Millisecond)
}
```

The evaluator for duration expressions already had its own copy of the rule, in `calculateDuration` at `promql/durations.go:107`. It truncates `seconds*1000` directly, with no rounding step, so float error can drop a whole millisecond:

```go
	return time.Duration(duration*1000) * time.Millisecond, nil
```

I ran both forms through `parser.ParseExpr` and `PreprocessExpr` at this PR's head, in a throwaway worktree:

```
foo[1.001]               Range=1.001s String=foo[1s1ms]
foo[1.001 * 1]           Range=1s String=foo[1.001 * 1]
foo offset 1.001         Offset=1.001s String=foo offset 1s1ms
foo offset (1.001 * 1)   Offset=1s String=foo offset (1.001 * 1)
```

I also compared the two formulas directly on every literal from 0.001 to 100 seconds in steps of 0.001. The first disagreements were 1.001, 1.003, 1.005 and so on; I stopped listing after the first eight. The `durations.go` truncation already existed before this PR. What the PR adds is a second copy of the "seconds to whole milliseconds" rule, and it doesn't match the first one. The PR's claim that literals get "the same resolution" as duration expressions is true about the resolution but not about the result.

> 🔧 **Fix:** Use one shared conversion from seconds to a millisecond duration, for both duration literals and evaluated duration expressions. `foo[X]` and `foo[X * 1]` must then give the same `Range` and `Offset`, and the five new `testExpr` cases must keep their current results.

---

Out of scope, but worth a look: the sub-millisecond duration expressions mentioned in the PR description (for example `foo[.0001 * 1]`) are still accepted at parse time and evaluate to a range of 0.
