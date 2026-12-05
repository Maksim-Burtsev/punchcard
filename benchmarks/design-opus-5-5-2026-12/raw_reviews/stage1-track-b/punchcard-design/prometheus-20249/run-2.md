## 🟡 Right shape, notes #1.

You can merge this as is. Moving the durations.go conversion onto the new helper would make the change's "same resolution as evaluation" claim fully true, but it doesn't need to block.

The change sits in the right layer. Before the PR, the parser built literal durations at nanosecond precision, and nothing downstream could honor that. `String()` prints through `model.Duration` (`promql/parser/printer.go:335`, `:396`, `:403`), the engine reads durations through `durationMilliseconds` (`promql/engine.go:1252`), and literals with units go through `model.ParseDuration` (`promql/parser/parse.go:964`), which also has millisecond resolution. Because the AST is where the extra precision came from, truncating there fixes the fault. It does not throw away input fidelity that any other consumer uses. The five copies of `math.Round(val*float64(time.Second))` in the grammar are now one helper with six call sites, and that helper hides a real rule. Nothing is cached, nothing grows without bound, and the regenerated parser contains no unrelated restructuring.

---

### 🟡 1 · Seconds-to-milliseconds conversion now lives in two places with different rounding

`promql/parser/parse.go:1222` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Steve McConnell (*Code Complete*).

The PR's premise is that literals now get "the same resolution that duration expressions already get in `promql/durations.go`". The resolution matches, but the conversion is written twice with different rounding, so a literal and an equal-valued expression can still end up with different ranges.

The new parser helper at `promql/parser/parse.go:1222` rounds to nanoseconds first and then truncates:

```go
func durationFromSeconds(val float64) time.Duration {
	return time.Duration(math.Round(val * float64(time.Second))).Truncate(time.Millisecond) // ← round ns, then truncate
}
```

The evaluator, at `promql/durations.go:107`, truncates the float milliseconds directly:

```go
	return time.Duration(duration*1000) * time.Millisecond, nil // ← truncates 1000.9999999999999 to 1000
```

With `1.001` seconds, the parser gives 1001 ms, but `1.001*1000` in float64 is `1000.9999999999999`, which the evaluator turns into 1000 ms. A parenthesized literal becomes a `DurationExpr` (`wrapParenDurationExpr`, `promql/parser/parse.go:1235`) and goes through the evaluator. So `foo[1.001]` and `foo[(1.001)]` end up with ranges 1 ms apart. Anyone who later changes how PromQL resolves durations has to remember to update both copies.

> 🧭 **Alternative:** Export the helper from the parser, for example as `parser.DurationFromSeconds`, and call it at `promql/durations.go:107` in place of `time.Duration(duration*1000) * time.Millisecond`. Keep the NaN, infinity and range checks that come before that line. Literals and evaluated duration expressions then share one conversion rule. If you don't want that in this PR, change the description to say the rounding still differs and leave a comment at both places pointing to the other.