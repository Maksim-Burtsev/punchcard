## 🟡 Ship with care.

Nothing blocks this merge. The one finding is that no test covers the new truncation in subquery ranges and steps. It can be closed in this PR or in a follow-up.

### 🟡 1 · Subquery range and step truncation has no test

The diff changes three conversions in `promql/parser/generated_parser.y` that no test reaches: the range and step of `subquery_expr` with a step, and the range of the step-less form. The new `foo[5m:.0001]` case only covers the `positive_duration_expr` rejection. That check is shared, so reverting the subquery `durationFromSeconds` calls would leave every listed case green. I found no subquery with a fractional literal in `parse_test.go`, `printer_test.go` or `promqltest/testdata`.

| Case | Input | Expected |
|---|---|---|
| subquery range and step below ms resolution | `foo[1.0015:1.0015]` | `SubqueryExpr.Range` and `.Step` are both `1001 * time.Millisecond` |
| step-less subquery range | `foo[1.0015:]` | `SubqueryExpr.Range` is `1001 * time.Millisecond`, `Step` is 0 |
| sub-ms subquery range is rejected | `foo[.0001:5m]` | parse error `duration must be greater than 0` at the range literal |

> 🔧 **Fix:** each row has a `testExpr` case that goes red when the matching subquery conversion is reverted to the untruncated form. The existing subquery cases keep their current ASTs.

---

Out of scope, but look at `promql/durations.go:107`. Duration expressions are converted with `time.Duration(duration*1000) * time.Millisecond`, which floors the float product. The new `durationFromSeconds` rounds to nanoseconds first. So `foo[1.001]` gets a 1001 ms range and `foo[(1.001)]` evaluates to 1000 ms. The same split already existed before this change, through the engine's `durationMilliseconds`. Using one shared conversion would close it.

I checked the rest by running a probe against the base and head trees:
- On head, `foo[.0001]` and `foo[5m:.0001]` are now rejected.
- `foo[1.0015]` gives `Range == 1001ms`.
- `foo offset .0006` prints `foo` and parses again.
- `foo[100y]` is unchanged.
- `TestParseExpressions` passes on head.
