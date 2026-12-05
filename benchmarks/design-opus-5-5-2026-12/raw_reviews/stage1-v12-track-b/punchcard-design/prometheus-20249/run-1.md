## 🟡 Right shape, notes #1.

You can merge this. Before the follow-up the description promises for duration expressions, decide which one place owns the millisecond-resolution rule.

Putting the truncation in the parser holds up. The other ways a duration gets into the AST already have millisecond resolution: `DURATION` tokens go through `model.ParseDuration` (`promql/parser/parse.go:963-968`), and evaluated duration expressions come out in whole milliseconds (`promql/durations.go:107`). Downstream, the printer formats durations through `model.Duration`, and the engine reads `Range` and `OriginalOffset` through `durationMilliseconds`. So the dropped sub-millisecond detail was never something the engine read. The diff also replaces five copies of `math.Round(numLit.Val*float64(time.Second))` with one helper. One design note remains.

---

### 🟡 1 · The millisecond-resolution rule for durations now lives in two packages, and their "greater than 0" checks disagree

`promql/parser/parse.go:1222` · *Principle:* **Treat duplicated knowledge as a defect on sight.** John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

The rule that a PromQL duration given in seconds becomes whole milliseconds, and must still be positive after that, is now written twice. One copy is the parser's new helper. The other is the duration-expression evaluator in `promql`. The two copies already differ: the parser checks positivity after truncating, while the evaluator checks the raw float. The description admits this gap (`foo[.0001 * 1]`) and leaves it open with no plan for closing it. Whoever next changes the resolution or the rounding will have to find and update both copies.

The parser's helper, at `promql/parser/parse.go:1222-1224`, and its positivity check, at `promql/parser/generated_parser.y:604`:

```go
func durationFromSeconds(val float64) time.Duration {
	return time.Duration(math.Round(val * float64(time.Second))).Truncate(time.Millisecond) // ← round to ns, then truncate to ms
}
// generated_parser.y:604
if numLit.Val <= 0 || durationFromSeconds(numLit.Val) <= 0 {   // ← positivity checked on the truncated value
```

The second copy, at `promql/durations.go:97` and `promql/durations.go:107`. The `promql` package already imports `parser` (`promql/durations.go:21`):

```go
if duration <= 0 && !allowedNegative {                 // ← positivity checked on the raw float
	return 0, fmt.Errorf("%d:%d: duration must be greater than 0", ...)
}
...
return time.Duration(duration*1000) * time.Millisecond, nil   // ← its own seconds→ms conversion
```

> 🧭 **Alternative:** Give the rule one home. Export the helper from `parser` (for example `parser.DurationFromSeconds`) and have `calculateDuration` in `promql/durations.go` use it in place of its own `time.Duration(duration*1000) * time.Millisecond`. Then apply the "greater than 0" check to the converted value there, the same way `generated_parser.y:604` now does. The parser, the evaluator and the printer would then all apply the same resolution and positivity rule. Keep the out-of-range and NaN guards in `calculateDuration`.