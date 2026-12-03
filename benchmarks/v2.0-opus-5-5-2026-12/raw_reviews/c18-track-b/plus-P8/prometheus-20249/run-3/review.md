## 🟡 Ship with care.

Nothing here blocks the merge. #1 is about how this change splits one rule across two places, and #2 lists the subquery paths that no test covers. Either can be fixed in this PR or filed for later.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | Literal durations and duration expressions now follow two different millisecond rules | `promql/parser/parse.go:1222` |
| 2 | 🟡 DESIGN | The subquery range and step truncation has no test | `promql/parser/generated_parser.y` |

---

### 🟡 1 · Literal durations and duration expressions now follow two different millisecond rules

`promql/parser/parse.go:1222` · The PR says this matches the resolution `promql/durations.go` already uses, but the two conversions round differently, so the same number gives different durations depending on how the query is written.

The diff adds the parser's own seconds-to-milliseconds conversion: it rounds to nanoseconds first, then truncates to milliseconds.

```go
func durationFromSeconds(val float64) time.Duration {
	return time.Duration(math.Round(val * float64(time.Second))).Truncate(time.Millisecond)
}
```

Duration expressions still go through the evaluator's separate copy at `promql/durations.go:107`. That copy truncates `val*1000` directly, with no rounding step, so a float that sits just below a whole millisecond drops one millisecond:

```go
	return time.Duration(duration*1000) * time.Millisecond, nil
```

I ran both forms through `NewInstantQuery` at this PR's head and read the resulting AST:

```
foo[1.001]           String()="foo[1s1ms]"       offset=0s range=1.001s
foo[(1.001)]         String()="foo[(1.001)]"     offset=0s range=1s
foo offset 1.003     String()="foo offset 1s3ms" offset=1.003s range=0s
foo offset (1.003)   String()="foo offset (1.003)" offset=1.002s range=0s
```

The base commit gives the same output, so this PR didn't create the off-by-one. What it does add is a second place that owns the "durations have millisecond resolution" rule, and it says the two places match when they don't. The next fix to either one (the sub-millisecond `foo[.0001 * 1]` case the PR set aside, for example) will have to find and update both.

> 🔧 **Fix:** Have one owner for converting float seconds to a millisecond `time.Duration`, used by both the parser literals and `durationVisitor.calculateDuration`, so that `foo[1.001]` and `foo[(1.001)]` give the same range. The exact-millisecond literals that parse today must keep their current values.

---

### 🟡 2 · The subquery range and step truncation has no test

`promql/parser/generated_parser.y` changes `rangeNl` and `stepNl` in both subquery actions (`[r:s]` and `[r:]`). The new tests only cover the rejection case `foo[5m:.0001]`, which never reads those values, so no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| subquery range and step with sub-millisecond parts | `foo[1.0015:1.0015]` | `SubqueryExpr.Range` and `Step` are both `1001 * time.Millisecond` |
| subquery with no step | `foo[1.0015:]` | `SubqueryExpr.Range` is `1001 * time.Millisecond`, `Step` is 0 |
| subquery range below 1 ms | `foo[.0001:1m]` | rejected with "duration must be greater than 0" at the range's position |

> 🔧 **Fix:** Each row needs a test that fails if the change is reverted. The existing `foo[5m:.0001]` and matrix-selector cases must keep passing.

---

Out of scope, but worth a look: `calculateDuration` in `promql/durations.go` applies its `<= 0` check to the float before truncating it, so `foo[(.0001)]` is accepted and evaluates to a 0 ms range. The PR already mentions this case and leaves it alone.
