## 🟡 Right shape, notes #1.

You can merge this. The parser is the right layer for the fix: unit literals already parse through `model.ParseDuration` at millisecond resolution (`promql/parser/parse.go:964`), `String()` prints through `model.Duration`, and the engine truncates with `durationMilliseconds` (`promql/engine.go:1252`). Bringing float-seconds literals down to that resolution doesn't discard anything those consumers use. One non-blocking note about where the seconds-to-milliseconds rule lives:

### 🟡 1 · The seconds-to-millisecond conversion and the "> 0" rule now live in two places with different formulas

`promql/parser/parse.go:1222` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

The PR makes "a PromQL duration has millisecond resolution" an explicit rule in the parser. The description also says this matches what `promql/durations.go` does. But the evaluator still has its own copy, and it computes the value differently. Whoever next changes duration resolution or rounding has to find both copies, and the PR's own "not covered" case (`foo[.0001 * 1]`) is a gap that the split creates.

The new helper in `promql/parser/parse.go:1222` rounds to nanoseconds and then truncates:

```go
func durationFromSeconds(val float64) time.Duration {
	return time.Duration(math.Round(val * float64(time.Second))).Truncate(time.Millisecond) // ← rule copy #1
}
```

`promql/durations.go:97` and `promql/durations.go:107` do the same job for duration expressions. The positivity check there runs on the float before truncation, and the conversion scales by 1000 with no rounding step:

```go
	if duration <= 0 && !allowedNegative {          // ← positivity checked before truncation
	...
	return time.Duration(duration*1000) * time.Millisecond, nil   // ← rule copy #2, different formula
```

The grammar's version of the positivity rule (`promql/parser/generated_parser.y:604`) checks the truncated value, while `calculateDuration` checks the raw float. So literals and expressions now apply different admission rules for the same concept.

> 🧭 **Alternative:** Export a single conversion from `promql/parser` (for example `parser.DurationFromSeconds`, built from the current helper's body). Use it at line 107 of `calculateDuration`, and move the `<= 0` check there to after the conversion. That way literals and duration expressions share one formula and one positivity rule. If you'd rather keep this PR small, at least put a comment on each copy pointing to the other, so they get changed together. Either way, the five grammar call sites stay as they are.