## 🟡 Right shape, notes #1.

The change can merge as it is. One piece of design debt is worth fixing now or recording: the rule for converting float seconds to a millisecond duration now lives in two places, and they round differently.

The fix is in the right layer. Unit-suffixed literals already reach the AST at millisecond resolution through `model.ParseDuration` (`promql/parser/parse.go:963-968`). The printer renders `Range`, `Step` and `OriginalOffset` through `model.Duration` (`promql/parser/printer.go:318`, `:335`, `:396`). The engine reads them through `durationMilliseconds` (`promql/engine.go:1252`, `:1535`, `:2527`, `:2832`; `promql/functions.go:479`). So no consumer reads the sub-millisecond part the parser used to keep, and normalizing float-seconds literals in the parser removes the one representation that didn't match the rest. The description's claim about downstream consumers holds.

### 🟡 1 · Float-seconds → millisecond duration conversion now has two homes with different rounding

`promql/parser/parse.go:1223` · *Principle:* **Duplicated knowledge is a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

Literals and duration expressions are the same kind of value, but two different functions now decide how each becomes a `time.Duration`. Whoever next touches one of them has to remember the other, or `foo[x]` and `foo[(x)]` can quietly end up with different ranges.

The new helper in `promql/parser/parse.go:1222-1224` rounds to nanoseconds first, then truncates:

```go
func durationFromSeconds(val float64) time.Duration {
	return time.Duration(math.Round(val * float64(time.Second))).Truncate(time.Millisecond) // ← round-to-ns, then truncate
}
```

The evaluator for duration expressions in `promql/durations.go:104-107` keeps its own copy of both the range bound and the conversion. That copy truncates `val*1000` directly, with no rounding step:

```go
	if duration > 1<<63/1e9 || duration < -(1<<63)/1e9 {   // ← bound kept in sync with the parser by comment only
		return 0, fmt.Errorf(...)
	}
	return time.Duration(duration*1000) * time.Millisecond, nil   // ← truncate(val*1000), no ns rounding
```

The description says the new helper gives literals "the same resolution that duration expressions already get in `promql/durations.go`". The resolution matches, but the rounding doesn't. When `val*1000` lands just below a whole number in float64, the two paths differ by 1 ms. A parenthesized literal is wrapped into a `DurationExpr` (`promql/parser/parse.go:1233-1236`), so it goes through the second path.

The overflow bound is already duplicated and kept in sync only by a comment (`durations.go:100-103`). This diff adds a second shared rule to that pair instead of giving both rules one home.

> 🧭 **Alternative:** Export the helper from `promql/parser` (for example `parser.DurationFromSeconds`, next to `durationLiteralOutOfRange`). Have `calculateDuration` call it in place of `time.Duration(duration*1000) * time.Millisecond`, and replace the hand-copied bound with the exported range check. Literals and evaluated expressions then share one conversion and one bound. The existing NaN/Inf and `<= 0` guards in `durations.go` stay where they are.