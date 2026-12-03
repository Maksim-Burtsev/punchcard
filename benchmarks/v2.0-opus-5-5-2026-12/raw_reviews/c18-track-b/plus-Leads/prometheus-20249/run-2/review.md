## 🟡 Ship with care.

Nothing here blocks the merge. The one finding is about the same seconds-to-milliseconds rule now existing in two places that round differently. It is worth closing in this PR, because the PR says they match.

### 🟡 1 · A bare literal and the same literal in parentheses evaluate to different durations

`promql/parser/parse.go:1222` · Anyone who writes the same number with and without parentheses can get a different range or offset. Near 1 ms, one form is accepted and the other selects an empty range.

The diff adds the parser's conversion at `promql/parser/parse.go:1222`. It rounds to the nearest nanosecond first and then truncates to whole milliseconds:

```go
func durationFromSeconds(val float64) time.Duration {
	return time.Duration(math.Round(val * float64(time.Second))).Truncate(time.Millisecond) // ← round to ns, then truncate
}
```

A literal in parentheses becomes a `DurationExpr`, and its value is converted later in `calculateDuration` at `promql/durations.go:107`. That code truncates the float straight to milliseconds:

```go
	return time.Duration(duration*1000) * time.Millisecond, nil // ← truncate the float, no ns rounding
```

The description says this change uses "the same resolution that duration expressions already get in `promql/durations.go`". The resolution is the same, but the rounding is not. I ran both forms through `ParseExpr` and then the engine's `durationVisitor` on this PR's head:

```text
foo[0.0019999999999]             Range=2ms String=foo[2ms] err=<nil>
foo[(0.0019999999999)]           Range=1ms String=foo[(0.0019999999999)] err=<nil>
foo[0.0009999999999]             Range=1ms String=foo[1ms] err=<nil>
foo[(0.0009999999999)]           Range=0s String=foo[(0.0009999999999)] err=<nil>
foo offset 4.0029999999999       Offset=4.003s String=foo offset 4s3ms err=<nil>
foo offset (4.0029999999999)     Offset=4.002s String=foo offset (4.0029999999999) err=<nil>
```

The PR description already accepts that a sub-millisecond duration expression slips through. What this adds is that the number at which the parser and the engine switch to the next millisecond is no longer the same. The project now has two separate rules for turning seconds into milliseconds, and they will keep drifting until one of them is the source of truth.

> 🔧 **Fix:** Use one seconds-to-duration conversion for both duration literals and evaluated duration expressions, so `foo[x]` and `foo[(x)]` always give the same `Range`. Keep the new `TestParseExpressions` cases and the existing `durations_test.go` cases passing.

---

The new `TestParseExpressions` cases pass on head. I did not revert the change to confirm they fail without it. Cleanup is done: the scratch worktrees are removed, and the repository's own tree was never changed.
