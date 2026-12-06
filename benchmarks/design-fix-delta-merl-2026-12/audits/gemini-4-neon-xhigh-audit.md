# Gemini 4 Neon XHigh — Blind Audit of Step 0 `🟠` Cards

Audited directly against `merl-frozen` at each PR's `<post_sha>` (`git show <post_sha>:<path>`) before reading Claude Opus 5.5 Max's independent audit.

## Summary (Blind Pass)

- **Audited:** all 6 `🟠` cards across the 5 `🟠` runs (`#1629` r1, `#1614` r1 & r2, `#1607` r2, `#1565` r2).
- **False claims:** `0 / 6` graded `false-claim`.
- **Initial blind count:** `3` clearly `would-fix` deltas (`#1629`, `#1614`, `#1565`) + `1` borderline (`#1607`).
- **Post-reconciliation note (after reading Opus 5.5 Max's audit):** Opus checked two deeper attribution/safety constraints that tightened the blind count from `3–4/17` down to **`2/17` (`11.8%`)**:
  1. On `#1629` r1 c1, `swift_walk`'s same-line gap already existed on `master` and was explicitly deferred by the fix commit, and fixing it touches shared `swift_walk` outside the delta (`defensible-strict`, not safe for autonomous reshape).
  2. On `#1607` r2 c1, the fake-`d`-keypress gate predated the fix delta and reshaping it touches the editor's untouched input router (`defensible-strict`).
  3. On `#1614` r1 c2 / r2 c1, Opus caught two minor factual blemishes (`:953` vs `:954`; `"neither guard"` inaccurate for `used.rs:132`) and proved the literal `"all six sites"` target is unsafe without scoping to helper extraction in touched code.
  We adopt Opus 5.5 Max's stricter **`2/17` (`3/34` runs)** count as the report headline.

## Card-by-Card (Blind Pass)

1. **`#1629` r1 c1 (`src/app/swift_typed/bare_call.rs:77`) — blind grade: `would-fix` (reconciled: `defensible-strict` per Opus scope check):**
   - Verified `bare_call.rs:77-82`, `:115`, `:132` verbatim at `107093b9`. The fix delta adds an ad-hoc `name:` substring scan inside `swift_closed` while `search::bindings` remains unfixed for same-line parameters and line 132's top-level branch keeps the gap.
2. **`#1614` r1 c1 (`src/search/kotlin_chain.rs:147`) — blind grade: `defensible-strict`:**
   - Verified `kotlin_chain.rs:147-188` and `jvm_rebound.rs:396-480` at `4478a217`. The `LAMBDA` regex is byte-identical to `KOTLIN`, but `lambda_binders` also runs `CASE`/`JAVA`/`SCALA` regexes and `lambda_open_at` takes `col: usize` whereas `kotlin_destructured` accepts `Option<usize>` (so the card's `col?` sketch would drop `col == None`). Real duplication, not worth churning the fix.
3. **`#1614` r1 c2 (`src/app/rust.rs:458`) — blind grade: `would-fix`:**
   - Verified `rust.rs:456-466` at `4478a217`. The fix delta adds an inline column-0 copy of `declares_mod`'s regex at `rust_crate_path` only, leaving `rust_resolve` and other `declares_mod → self::` resolvers out of sync.
4. **`#1614` r2 c1 (`src/app/rust.rs:456`) — blind grade: `would-fix`:**
   - Same core defect caught independently in run 2.
5. **`#1607` r2 c1 (`src/app/background.rs:335`) — blind grade: borderline `would-fix` / `defensible-strict`:**
   - Verified `background.rs:335-343` at `bb7a527c`. Appending `card_takes_keys` to `definition_tick`'s hand-copied key-interceptor check after a real drift bug is a genuine structural smell, though small and rooted in the PR's pre-fix architecture.
6. **`#1565` r2 c1 (`src/git.rs:942`) — blind grade: `would-fix` (confirmed by history `#1566`):**
   - Verified `src/git.rs:941-955` at `8ee3fce3`. The fix delta introduces `std::env::temp_dir()` + `std::process::id()` inside `changed_in`, bypassing `crate::real::pid()` and `<git-dir>/merl/` on a path reached from `src/web.rs:121`. Confirmed by `merl` commit `581bf91f8` (`#1566`), which had to hotfix `changed_in` after `std::env::temp_dir()` panicked in WASI.
