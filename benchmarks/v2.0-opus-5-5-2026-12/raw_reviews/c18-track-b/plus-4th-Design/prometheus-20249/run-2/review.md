## 🟡 Ship with care.

Nothing here blocks the merge. The one finding is that the parser and `promql/durations.go` now each convert seconds to milliseconds, and they round differently. It is worth fixing in this PR or filing right after it.

### 🟡 1 · The same literal gets a different duration once it is written as an expression

`promql/parser/parse.go:1222` · A user who wraps a range or offset literal in parentheses or arithmetic can get a duration one millisecond shorter than the bare literal gives.

The diff adds the parser's conversion from seconds, which rounds to nanoseconds first and then truncates to milliseconds:

```go
func durationFromSeconds(val float64) time.Duration {
	return time.Duration(math.Round(val * float64(time.Second))).Truncate(time.Millisecond) // ← round to ns, then truncate
}
```

Duration expressions such as `foo[(4.0039999999999)]` or `foo[4.0039999999999 * 1]` stay `DurationExpr` nodes. The engine evaluates them with its own copy of the rule in `promql/durations.go:107`:

```go
	return time.Duration(duration*1000) * time.Millisecond, nil // ← truncate float ms directly, no ns rounding
```

I ran both lines on the same inputs in a standalone Go program. For `0.0029999999999`, the parser gives `3ms` and `durations.go` gives `2ms`. For `4.0039999999999`, the parser gives `4.004s` and `durations.go` gives `4.003s`. For `1.0015` and `0.0001`, both give the same result.

The PR description says the literals get "the same resolution that duration expressions already get". The resolution does match, but the rounding does not. So the seconds-to-duration rule now lives in two places that disagree, and the next fix to one copy will not reach the other.

> 🔧 **Fix:** Use one shared conversion for both number literals and evaluated duration expressions, so that `foo[x]` and `foo[(x)]` always give the same `time.Duration`. The new `TestParseExpressions` cases and the existing `durations_test.go` cases must keep passing.

---

Out of scope, and the PR already says so: an expression that evaluates to less than 1 ms, such as `foo[.0001 * 1]`, still passes the parser's `> 0` check and becomes a 0 ms range at evaluation time.
