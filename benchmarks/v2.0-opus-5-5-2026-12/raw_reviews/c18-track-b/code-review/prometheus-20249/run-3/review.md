5 findings (1 🔴 Important, 3 🟣 Pre-existing, 1 🟡 Nit):

1. 🔴 Important `promql/parser/parse.go:1051`: Queries that set an offset twice can now parse without an error when the first offset is under 1ms. `addOffset` decides whether an offset was already set by checking `*orgoffsetp != 0`, and `durationFromSeconds` now turns literals such as `.0001` into exactly 0. Fix: use an explicit 'offset set' flag, or check the NumberLiteral rather than the truncated duration, so a sub-millisecond offset still counts as set.

   Failure scenario: `foo offset .0001 offset 1h` (or `foo[5m:1m] offset 0.0005 offset 2h`): before this change the first offset was stored as 100µs and the second one raised 'offset may not be set multiple times'. Now the first offset is truncated to 0, the check passes, and the query is accepted with a 1h offset.

2. 🟣 Pre-existing `promql/durations.go:107`: Duration expressions are still truncated differently from literals, so the same number gives a different range depending on how it is written. The parser rounds to nanoseconds before truncating to milliseconds (`durationFromSeconds`). `calculateDuration` truncates the float directly with `time.Duration(duration*1000)`, which loses a millisecond to float error. Fix: use the same conversion (round to ns, then Truncate(ms)) in calculateDuration, for example by exporting the parser helper.

   Failure scenario: `foo[1.001]` gives Range=1001ms in the parser. `foo[(1.001)]` or `foo[1.001 + 0]` goes through calculateDuration: 1.001*1000 = 1000.9999999999999 truncates to 1000ms, so the range differs from what is printed and what the literal form gives.

3. 🟣 Pre-existing `promql/durations.go:97`: The PR rejects sub-millisecond positive literals in ranges and steps, but duration expressions that evaluate below 1ms are not rejected. `calculateDuration` checks `duration <= 0` on the float before truncating to whole milliseconds, so a value such as 0.0001s passes the check and then becomes a 0 range or step. Fix: apply the `<= 0` check to the truncated time.Duration, as the parser now does.

   Failure scenario: `foo[1ms/10]` or `foo[5m:(1ms/10)]` passes the check with duration=0.0001 and then truncates to Range/Step = 0. The query runs with a zero range, or a zero subquery step, which could loop or misbehave in evaluation, while `foo[.0001]` is rejected.

4. 🟣 Pre-existing `promql/parser/parse.go:1223`: A literal just inside the `durationLiteralOutOfRange` limit can still overflow. `math.Round(val*1e9)` can round up to 2^63, and converting that to time.Duration (int64) is implementation-defined. The bound check runs on the float seconds, not on the rounded nanosecond value. Fix: check the rounded float against math.MaxInt64 before converting, or tighten the bound.

   Failure scenario: A literal such as `foo offset 9223372036.854775807` passes the out-of-range check, but val*1e9 rounds to 9.223372036854775808e18. The int64 conversion then wraps to a negative or saturated offset, depending on platform.

5. 🟡 Nit `promql/parser/generated_parser.y:604`: The `numLit.Val <= 0` half of the new condition is redundant, because `durationFromSeconds(numLit.Val) <= 0` already covers every non-positive value. The redundant check adds a second source of truth that could drift. Fix: keep only the truncated-duration check, here and in the matching generated_parser.y.go line 1705.

   Failure scenario: No wrong output; this is readability and maintenance only.
