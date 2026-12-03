7 findings (5 🟣 Pre-existing, 2 🟡 Nit):

1. 🟣 Pre-existing `promql/durations.go:107`: Duration expressions still accept positive values below 1ms and turn them into a 0 range or step. Literals are now rejected for this, so `foo[.0001]` fails to parse while `foo[(0.0001)]`, `foo[0.0001+0]` and `foo[5m:(0.0001)]` parse and run with Range/Step = 0. The cause is that calculateDuration checks `duration <= 0` on the float before `time.Duration(duration*1000)*time.Millisecond` truncates it. Fix: check for <= 0 again after converting, with the same rule as positive_duration_expr.

   Failure scenario: `foo[(0.0001)]` parses (checked: String() gives `foo[(0.0001)]`), and evaluation sets MatrixSelector.Range=0, which quietly returns empty results. `foo[0.0001]` gives a parse error. `foo[5m:(0.0001)]` gets Step=0 and quietly falls back to the default eval interval.

2. 🟣 Pre-existing `promql/durations.go:107`: Duration expressions and literals convert seconds to milliseconds differently, so the same number gives different durations. The commit message says the new literal path matches how expressions are evaluated, but it doesn't. calculateDuration truncates `duration*1000` with no rounding first, while durationFromSeconds rounds to nanoseconds and then truncates. Fix: have calculateDuration call the same helper (round to ns, then truncate to ms).

   Failure scenario: `foo[1.001]` gives Range=1.001s but `foo[(1.001)]` gives Range=1s, because 1.001*1000 = 1000.9999999. Checked with a Go program: time.Duration(1.001*1000)*time.Millisecond = 1s, durationFromSeconds(1.001) = 1.001s.

3. 🟣 Pre-existing `promql/parser/printer.go:428`: Duration literals inside duration expressions lose milliseconds when printed, so String() doesn't round-trip, which is the problem this change set out to fix. NumberLiteral.String converts `node.Val*1e9` straight to model.Duration, and the float-to-int conversion truncates 1000999999.99 down to 1s. Fix: convert with math.Round (or durationFromSeconds) before formatting.

   Failure scenario: Checked: `foo[1s1ms + 0]` prints as `foo[1s + 0]` and `foo offset (1s1ms)` prints as `foo offset (1s)`. Re-parsing the printed form changes the query.

4. 🟣 Pre-existing `promql/parser/parse.go:1229`: A literal right at the upper limit gets past the out-of-range check and overflows in durationFromSeconds. durationLiteralOutOfRange uses `>`, but the float for 9223372036.854775807 equals 2^63/1e9, and `val*1e9` = 2^63 doesn't fit in an int64. The result depends on the platform: it saturates on arm64 and becomes MinInt64 on amd64, which turns a positive offset negative. Fix: use `>=` for the upper bound (here and in durations.go).

   Failure scenario: On amd64, `foo offset 9223372036.854775807` would give OriginalOffset = MinInt64, a huge negative offset that looks into the future. On arm64 (tested) it prints `offset 106751d23h47m16s854ms`.

5. 🟣 Pre-existing `promql/parser/generated_parser.y:619`: A NaN offset literal is accepted and turned into a duration that depends on the platform. `foo offset NaN` passes durationLiteralOutOfRange, because comparisons with NaN are false, and durationFromSeconds then does `time.Duration(math.Round(NaN))`. Fix: reject NaN and Inf in durationLiteralOutOfRange, as calculateDuration already does for expressions.

   Failure scenario: Checked on arm64: `foo offset NaN` parses as `foo` (offset 0, ignored without warning). On amd64 the conversion gives MinInt64, a huge negative offset.

6. 🟡 Nit `promql/parser/generated_parser.y:604`: Queries that used to parse now fail. A positive range or step literal below 1ms, like `foo[.0001]` or `foo[5m:.0001]`, was accepted before and is now a parse error. Rule files or dashboards that contain one will fail to load after an upgrade. Fix: confirm this is intended, and label it a [CHANGE] in the release notes (or document it) rather than a silent bugfix.

   Failure scenario: A recording rule with `rate(x[.0005])` loaded fine before this change. After it, the rule file fails to load with 'duration must be greater than 0'.

7. 🟡 Nit `promql/parser/generated_parser.y:604`: The `numLit.Val <= 0 ||` check is redundant, because `durationFromSeconds(numLit.Val) <= 0` already covers every value it catches. Fix: keep only the durationFromSeconds check, and add a comment that it also catches sub-millisecond values.

   Failure scenario: No wrong behaviour, only a duplicated condition in the grammar and in the generated parser (generated_parser.y.go:1705).
