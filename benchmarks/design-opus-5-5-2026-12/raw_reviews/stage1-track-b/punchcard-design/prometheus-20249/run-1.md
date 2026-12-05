## 🟡 Right shape, notes #1.

You can merge this as it is. Truncating duration literals in the parser is the right fix. One follow-up is worth doing: give the seconds-to-milliseconds conversion one shared home.

Before accepting the parse-time truncation, I checked the PR's claim that nothing downstream reads below milliseconds. Every consumer of `Range`, `Step` and `OriginalOffset` already works in milliseconds:
- the engine converts them with `durationMilliseconds` (`promql/engine.go:1252`, used at `:2526-2527`);
- the API AST translator calls `.Milliseconds()` (`web/api/v1/translate_ast.go:86-102`);
- the printer goes through `model.Duration` (`promql/parser/printer.go:335`).

So no consumer loses data it was using. The parser is the right layer to settle the precision of a literal.

---

### 🟡 1 · Literals and duration expressions now round seconds to milliseconds in two different ways

`promql/parser/parse.go:1222` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Steve McConnell (*Code Complete*).

The PR says literals now get "the same resolution that duration expressions already get in `promql/durations.go`". In fact it adds a second conversion with a different formula, and the two disagree on ordinary inputs. Take `foo[1.001]`:
- written as a plain literal, it now gets a `Range` of 1001 ms;
- written as `foo[(1.001)]` or `foo[1.001 + 0]`, it is evaluated in `durations.go` and gets 1000 ms. There, `1.001*1000` is `1000.9999999999999` and the integer conversion truncates it.

For `i/1000` from 0.001 s up to just under 100 s, 741 values come out differently under the two formulas. The same split explains the gap the PR description admits, where `foo[.0001 * 1]` is still accepted. The parser's "greater than 0" check runs after truncating, but `durations.go:98` checks `duration <= 0` before it truncates.

The new helper, `promql/parser/parse.go:1222`:

```go
func durationFromSeconds(val float64) time.Duration {
	return time.Duration(math.Round(val * float64(time.Second))).Truncate(time.Millisecond) // ← round to ns, then truncate to ms
}
```

The existing conversion it claims to match, `promql/durations.go:107`:

```go
	return time.Duration(duration*1000) * time.Millisecond, nil // ← float*1000, then truncate to an integer
```

> 🧭 **Alternative:** Export a single conversion from `promql/parser`, next to `durationLiteralOutOfRange`, which `durations.go` already mirrors by comment. Have `calculateDuration` in `promql/durations.go` call it, and apply its "must be greater than 0" check to the converted value, just as `generated_parser.y:604` now does. Then a literal and the same literal in parentheses or in an expression produce the same duration. The sub-millisecond gap the description leaves open also closes, with no third copy needed. Literal behavior and the new `testExpr` cases stay the same.