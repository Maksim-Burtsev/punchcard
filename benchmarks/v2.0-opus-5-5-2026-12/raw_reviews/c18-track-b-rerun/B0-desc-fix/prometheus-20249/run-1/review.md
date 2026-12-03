## 🟡 Ship with care.

Nothing blocks the merge. One gap is worth closing in this PR: the new truncation in subquery ranges and steps is never tested with a value that should be kept.

### 🟡 1 · Subquery range and step truncation has no test

`promql/parser/generated_parser.y` (and the regenerated `generated_parser.y.go`) now sends subquery range and step literals through `durationFromSeconds` in both subquery rules. The new tests reach those rules only with `foo[5m:.0001]`, which is rejected as an error. Nothing checks the `Range` or `Step` a subquery ends up with after truncation:

| Case | Input | Expected |
|---|---|---|
| range and step both have sub-millisecond parts | `foo[1.0015:1.0015]` | `SubqueryExpr.Range` and `Step` are both `1001 * time.Millisecond` |
| range with no step (the `expr [ range : ]` rule) | `foo[1.0015:]` | `SubqueryExpr.Range` is `1001 * time.Millisecond` |
| subquery with no step, range below 1 ms | `foo[.0001:]` | parse error "duration must be greater than 0" at 4–9 |

> 🔧 **Fix:** Add a test for each row above, and make sure each one fails when the subquery lines go back to the old conversion. The matrix-selector and offset cases this PR adds must keep passing.

---

Out of scope, but worth a look: `promql/durations.go:107` converts seconds to a duration with its own copy of the rule, `time.Duration(duration*1000) * time.Millisecond`, and it doesn't round to nanoseconds first. As a result, `foo[1.001]` gets a range of 1s1ms while `foo[(1.001)]` evaluates to 1s. I ran both on base and on head and got the same split each time, so this PR didn't cause it. But the description says the two code paths behave the same, and that's only true of their resolution, not their rounding. Having both paths use one helper would settle it.
