5 findings (3 🟣 Pre-existing, 2 🟡 Nit):

1. 🟣 Pre-existing `promql/durations.go:106`: The same duration gives different values depending on whether it is written as a bare literal or inside a duration expression. The new durationFromSeconds rounds to nanoseconds and then truncates, but calculateDuration still uses time.Duration(duration*1000)*time.Millisecond, which drops float error without rounding. Fix: make calculateDuration use durationFromSeconds (or the same round-then-truncate logic) so both paths agree.

   Failure scenario: `foo[1.001]` now parses to Range=1.001s. `foo[(1.001)]` or `foo[1.001+0]` is evaluated through calculateDuration as time.Duration(1000.9999999)*ms = 1s (checked in Go). The two queries select different windows, which contradicts the new doc comment saying the AST matches the evaluated resolution.

2. 🟣 Pre-existing `promql/durations.go:94`: A sub-millisecond positive range or step inside a duration expression is still accepted and becomes a zero duration, even though the parser now rejects the same value as a literal. calculateDuration runs the `duration <= 0` check on the raw float, before the millisecond truncation. Fix: convert to the millisecond-truncated time.Duration first, then reject results <= 0 when negatives are not allowed.

   Failure scenario: `foo[.0001]` now fails with "duration must be greater than 0". `foo[(.0001)]`, `foo[.0001*1]` or `foo[5m:(.0001)]` passes the check and gets Range/Step = 0. A zero subquery step silently falls back to the default evaluation interval, and a zero range gives an empty window.

3. 🟣 Pre-existing `promql/parser/parse.go:1223`: durationFromSeconds does not guard against int64 overflow at the upper bound that durationLiteralOutOfRange still allows. val = 1<<63/1e9 rounds to float 9223372036.854776, and multiplying by 1e9 gives exactly 2^63, so time.Duration(...) is implementation-defined (MinInt64 on amd64). The literal then fails the new `durationFromSeconds(...) <= 0` check with a misleading "must be greater than 0" error, or, in the offset path, turns into a huge negative offset. Fix: make the bound check exclusive (use >= against the float value of 2^63/1e9), or clamp inside durationFromSeconds.

   Failure scenario: `foo[9223372036.854775807]` passes the out-of-range check. The conversion overflows to a negative Duration, and the user gets "duration must be greater than 0" instead of "duration out of range". `foo offset 9223372036.854775807` gets a negative offset.

4. 🟡 Nit `promql/parser/generated_parser.y:604`: Queries that used to work now fail to parse: any positive range or step literal under 1ms, such as `rate(x[0.0005])` or `x[5m:0.0002]`, is a parse error. Rule files that contain such expressions will fail to load after upgrading. Fix: if this is intended, call it out as a [CHANGE] in the release notes and CHANGELOG. Otherwise consider rounding up to 1ms instead of rejecting.

   Failure scenario: A recording rule `x[5m:0.0002]` loaded fine before this commit. After it, rule loading fails with "duration must be greater than 0".

5. 🟡 Nit `promql/parser/parse_test.go:2829`: The tests do not cover the step-less subquery path (`expr[range:]`, grammar line ~721), which the change also edited. That path only goes through the positive_duration_expr check. Fix: add a table case such as `foo[.0001:]` expecting "duration must be greater than 0", and one such as `foo[1.0015:]` expecting Range=1001ms.

   Failure scenario: A later regression in the `subquery_expr: expr LEFT_BRACKET positive_duration_expr COLON RIGHT_BRACKET` action, such as reverting to the old conversion, would not be caught. AGENTS.md: "Bug fixes require a test that reproduces the bug."
