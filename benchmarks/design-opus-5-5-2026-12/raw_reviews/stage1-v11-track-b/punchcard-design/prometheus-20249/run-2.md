## 🟡 Right shape, note #1.

The parser is the right place for this fix and it can merge. One non-blocking note: the rule that turns float seconds into a whole-millisecond duration now lives in two places, and they use different arithmetic. Fold them into one when convenient.

Checked architectural facts behind the verdict:
- **The parser is the right owner.** Durations written with units, like `5m`, already arrive at millisecond resolution through `model.ParseDuration` (`promql/parser/parse.go:963-969`). The printer can only write milliseconds, because it goes through `model.Duration` (`promql/parser/printer.go:318,335,396`). So the only way to get a sub-millisecond value into the AST was a bare float number of seconds. Normalizing that value where it is parsed fixes the fault where it starts. The printer can't be the fix: it has no way to write a unit below one millisecond.
- **The discarded precision wasn't carrying meaning.** I read the engine code that uses `Range` and `OriginalOffset`. It converts them with `durationMilliseconds`, which truncates (`promql/engine.go:1252`, `:1535`, `:2526-2529`, `:2832`), and the window calculations in `promql/functions.go:479,557,650` do the same. Duration expressions are evaluated at millisecond resolution too (`promql/durations.go:107`). Truncating in the AST makes it agree with what evaluation already did, so no information that mattered is lost.
- **The new helper earns its place.** `durationFromSeconds` replaces six copies of `time.Duration(math.Round(numLit.Val*float64(time.Second)))` in the grammar. It has no callers outside the parser and adds no new layer or setting.
- **The change is one coherent edit.** It touches the grammar, the regenerated parser, one helper, and tests. Nothing is restructured alongside the behavior change.

---

### 🟡 1 · Seconds-to-milliseconds conversion and its >0 check live in two places with different formulas

`promql/parser/parse.go:1223` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

The fact "a duration given in seconds becomes a whole-millisecond `time.Duration`, and it must be greater than 0 after that conversion" now has two homes. Whoever next changes the language's duration resolution or rounding has to find both, and nothing links them.

In `promql/parser/parse.go:1222-1223`, the new helper rounds to nanoseconds and then truncates:

```go
func durationFromSeconds(val float64) time.Duration {
	return time.Duration(math.Round(val * float64(time.Second))).Truncate(time.Millisecond)  // ← copy 1: round to ns, then truncate to ms
}
```

In `promql/durations.go:97` and `:107`, duration expressions are evaluated with a different formula, and the positivity check runs on the float before conversion:

```go
	if duration <= 0 && !allowedNegative {           // ← >0 checked on the raw float
	...
	return time.Duration(duration*1000) * time.Millisecond, nil   // ← copy 2: float*1000, int truncation
```

The same literal can take either path. The grammar wraps a parenthesized literal in a `DurationExpr` (`promql/parser/generated_parser.y:1412-1414`, and `wrapParenDurationExpr` in `parse.go`). So `foo[.0001]` gets the new post-conversion check at `generated_parser.y:604`, while `foo[(.0001)]` gets the pre-conversion check in `durations.go`. The PR description already admits this gap ("left that alone to keep this change small"). Admitting a gap doesn't remove it; it shows the rule still has two homes. This is cold code that is cheap to change, so the note doesn't block.

> 🧭 **Alternative:** Give the conversion one home. Export the helper from the parser, for example as `parser.DurationFromSeconds`, and have `calculateDuration` in `promql/durations.go` return it in place of `time.Duration(duration*1000) * time.Millisecond`. In both places, run the `<= 0` check on the converted value, matching `generated_parser.y:604`. Negative offsets (`allowedNegative`) and the existing out-of-range bound must keep working. If you'd rather not add to the parser package's public API, at least put cross-referencing comments next to both copies, so changing one points to the other.