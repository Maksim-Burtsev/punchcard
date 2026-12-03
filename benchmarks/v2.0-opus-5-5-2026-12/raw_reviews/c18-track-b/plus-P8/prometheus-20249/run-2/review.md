## 🟡 Ship with care.

Nothing here blocks the merge. The one finding is that the change claims to match the existing seconds-to-milliseconds conversion in `promql/durations.go`, but its new copy of that rule rounds differently. Making them agree is worth doing in this PR or right after it.

### 🟡 1 · Literal and expression durations still turn the same seconds into different milliseconds

`promql/parser/parse.go:1222` · Someone who writes `foo[1.001]` gets a 1001 ms range, but `foo[(1.001)]` or `foo[1.001 * 1]` gets 1000 ms. The PR description says the two paths now share one resolution, and they don't.

The diff adds the parser's conversion in `durationFromSeconds` at `promql/parser/parse.go:1222`:

```go
func durationFromSeconds(val float64) time.Duration {
	return time.Duration(math.Round(val * float64(time.Second))).Truncate(time.Millisecond) // ← round to ns, then truncate
}
```

Duration expressions go through a second copy of the same rule, in `calculateDuration` at `promql/durations.go:107`:

```go
	return time.Duration(duration*1000) * time.Millisecond, nil // ← float truncation, no rounding step
```

For 1.001 s, the float product `1.001*1000` comes out just below 1001, so the second copy truncates to 1000 ms. The first copy rounds to nanoseconds before truncating and gets 1001 ms. I parsed each query at the PR head and evaluated any range expression with `durationVisitor.calculateDuration`:

```text
foo[1.001]       range=1.001s String()=foo[1s1ms] err=<nil>
foo[(1.001)]     range=1s String()=foo[(1.001)] err=<nil>
foo[1.001 * 1]   range=1s String()=foo[1.001 * 1] err=<nil>
```

The base commit prints the same three lines, so the divergence is older than this PR. What this PR adds is that the "truncate to whole milliseconds" rule now lives in two places, with a comment and a release note saying they match. The next fuzz round trip that compares a literal with its parenthesized form will find exactly this mismatch.

> 🔧 **Fix:** Convert seconds to a duration in one place, shared by literals and duration expressions, so `foo[1.001]` and `foo[(1.001)]` select the same range. Keep the new rejection of sub-millisecond range and step literals.

---

Out of scope, but look at this: `foo[(.0001)]` still passes `calculateDuration`'s `duration <= 0` check and evaluates to a 0 s range. The description already lists this as a known gap.
