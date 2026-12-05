## 🟡 Right shape, notes #1.

This can merge as is. The one note below is non-blocking design debt to fix in a follow-up. Truncating in the parser makes the AST's `time.Duration` fields match the resolution that the printer and the engine already use. In `promql/parser/printer.go` the printer goes through `model.Duration`, and in `promql/engine.go` the engine reads those fields through `durationMilliseconds` (the code I checked at lines 1535, 2526–2529, 2831–2832 and 3480–3488). So the change normalizes to the resolution the domain already uses. It isn't hiding a formatter mismatch for one consumer.

### 🟡 1 · The millisecond rule now lives in two places: parser literals and evaluated duration expressions

`promql/parser/parse.go:1222` · *Principle:* **Treat duplicated knowledge as a defect** — John Ousterhout (*A Philosophy of Software Design*), Dave Thomas & Andy Hunt (*The Pragmatic Programmer*).

Two rules now exist in two places each: how a seconds value becomes a millisecond `time.Duration`, and whether a range or step must be positive before or after truncation. Each place uses its own conversion and its own check. Whoever changes duration resolution or validation next has to find and update both sides. The PR description shows that the two already disagree: `foo[.0001]` is rejected at parse time, while `foo[.0001 * 1]` is accepted and becomes 0 when evaluated.

The parser's new copy is at `promql/parser/parse.go:1222`:

```go
func durationFromSeconds(val float64) time.Duration {
	return time.Duration(math.Round(val * float64(time.Second))).Truncate(time.Millisecond) // ← rule copy #1: round to ns, then truncate to ms
}
```

The evaluator's existing copy is at `promql/durations.go:97` and `promql/durations.go:107`:

```go
	if duration <= 0 && !allowedNegative {   // ← positivity checked on the raw float, before truncation
	...
	return time.Duration(duration*1000) * time.Millisecond, nil   // ← rule copy #2: different conversion arithmetic
```

`promql/durations.go:21` already imports `github.com/prometheus/prometheus/promql/parser`, so the two copies can share one implementation without adding a new dependency edge.

> 🧭 **Alternative:** Export the parser helper, for example as `parser.DurationFromSeconds`. Use it in `durationVisitor.calculateDuration` in place of `time.Duration(duration*1000) * time.Millisecond`, and run the `!allowedNegative` positivity check on the truncated result. Then literals and duration expressions convert and validate durations through one function. Keep the existing NaN/Inf and out-of-range guards in front of it. The description says this was "left alone to keep this change small". It is acceptable as a named temporary second copy, but it should get a follow-up instead of becoming permanent.