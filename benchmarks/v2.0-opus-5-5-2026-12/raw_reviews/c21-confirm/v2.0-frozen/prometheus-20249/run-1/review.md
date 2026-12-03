## 🟡 Ship with care.

Nothing blocks the merge. The parser change is correct and puts the conversion in one place, but three of its six call sites (the subquery range and step) are not covered by any test, and that is worth fixing in this PR.

### 🟡 1 · The subquery range and step truncation has no test

`promql/parser/generated_parser.y` (and the regenerated `generated_parser.y.go`) now truncates subquery ranges and steps to milliseconds. I reverted those three sites (`generated_parser.y.go` lines 1796, 1800 and 1817) to the old `math.Round` conversion in a throwaway worktree, and `go test ./promql/parser` still passed. The new tests only cover the range selector, `offset`, and the `> 0` check on a sub-millisecond step.

| Case | Input | Expected |
|---|---|---|
| subquery range is truncated | `foo[1.0015:1m]` | `SubqueryExpr.Range == 1001ms` |
| subquery step is truncated | `foo[5m:1.0015]` | `SubqueryExpr.Step == 1001ms` |
| range-only subquery is truncated | `foo[1.0015:]` | `SubqueryExpr.Range == 1001ms` |
| sub-millisecond subquery range is rejected | `foo[.0001:1m]` | `duration must be greater than 0` at 4–9 |

> 🔧 **Fix:** each row has a test that fails when its site is reverted to the old conversion, and the existing `TestParseExpressions` cases keep passing.

---

Out of scope, but worth a look: the description says this matches the resolution in `promql/durations.go`, but that file converts with `time.Duration(duration*1000) * time.Millisecond`, which truncates float error downward. Your helper rounds to nanoseconds first, so the two disagree on many inputs. I ran both versions: on main and on this PR, `foo[1.001]` evaluates to 1.001s while `foo[(1.001)]` evaluates to 1s, and `foo offset 1.003` gives 1.003s while `foo offset (1.003)` gives 1.002s. This mismatch is older than your change. The cleanest fix is a single shared conversion that both the parser and `durations.go` call.
