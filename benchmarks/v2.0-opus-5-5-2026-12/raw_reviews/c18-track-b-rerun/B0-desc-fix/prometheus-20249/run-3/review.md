## 🟡 Ship with care.

Nothing here blocks the merge. One design issue is worth fixing in this PR: the new seconds-to-milliseconds conversion is a second copy of a rule that `promql/durations.go` already has, and the two copies round differently.

### 🟡 1 · Literal and expression durations now truncate to milliseconds by two different rules

`promql/parser/parse.go:1222` · A query author who wraps a literal in parentheses gets a range or offset 1 ms shorter than the bare literal gives. The new helper doesn't remove that gap: it puts a second copy of the "seconds → whole milliseconds" rule beside the first.

The diff adds the parser's conversion in `durationFromSeconds` at `promql/parser/parse.go:1222`. It rounds to nanoseconds first and then truncates:

```go
func durationFromSeconds(val float64) time.Duration {
	return time.Duration(math.Round(val * float64(time.Second))).Truncate(time.Millisecond) // ← round to ns, then truncate
}
```

The same rule for duration expressions already lives in `calculateDuration` at `promql/durations.go:107`. That copy truncates the float product directly, so binary representation error can drop a millisecond:

```go
	return time.Duration(duration*1000) * time.Millisecond, nil // ← 1.001*1000 = 1000.999… → 1000ms
```

I parsed both forms with the head build and ran each AST through `durationVisitor`:

```
foo[1.001]           -> 1.001s  String()=foo[1s1ms]
foo[(1.001)]         -> 1s  String()=foo[(1.001)]
foo offset 1.003     -> 1.003s  String()=foo offset 1s3ms
foo offset (1.003)   -> 1.002s  String()=foo offset (1.003)
```

The description says literals now get "the same resolution that duration expressions already get". The resolution is the same, but the rounding is not, so the two paths still disagree. The next person who changes either rule has to know the other one exists.

> 🔧 **Fix:** Use one seconds-to-duration conversion for both literals and evaluated duration expressions, so that `foo[1.001]` and `foo[(1.001)]` produce the same `Range`. The new `testExpr` cases must still hold: `foo[.0001]` rejected, and `foo[1.0015]` giving 1001 ms.

Out of scope, but worth a look: the difference between parenthesized and bare literals was there before this change, because the parser kept full nanoseconds while `durations.go` truncated. This PR only makes both sides claim millisecond semantics.
