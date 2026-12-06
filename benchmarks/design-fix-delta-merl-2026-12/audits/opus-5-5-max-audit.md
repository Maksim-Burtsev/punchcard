## Bottom line

Step 0 clears the pre-registered bar, but only just. I count **2 of 17 deltas** (#1565, #1614) and **3 of 34 runs** with a genuine `would-fix` 🟠, and **0 false claims** among the 6 cards. However, 3 of the 6 cards are `defensible-strict`, and the reshapes they ask for reach into code the fix never touched. My recommendation is to ship the 1 bounded reshape commit, but only with the scope guard below. Without it, the "safe for autonomous reshape" condition isn't met. #1614 is the swing vote: relabel it and the count falls to 1/17, which means report-only.

| # | Card | Anchors | Delta | Grade | Safe to auto-reshape? |
|---|---|---|---|---|---|
| 1 | #1629 r1 c1 · local `name:` scan instead of `search::bindings` | exact | scan is new; the gap was already on master and deferred | defensible-strict | ❌ needs untouched `swift_walk` |
| 2 | #1614 r1 c1 · Kotlin `LAMBDA` + `open` duplicate existing helpers | exact, one false sketch note | introduced | defensible-strict | ⚠️ churns the fix's own code |
| 3 | #1614 r1 c2 · `self::` rule fixed at 1 of 6 sites | `:953` should be `:954` | made worse | would-fix | ⚠️ only if narrowed |
| 4 | #1614 r2 c1 · same finding | "neither guard" is wrong for `used.rs:132` | made worse | would-fix | ⚠️ only if narrowed |
| 5 | #1607 r2 c1 · late-answer gate copies key routing | exact | mostly existed before the fix | defensible-strict | ❌ editor's input router, untouched |
| 6 | #1565 r2 c1 · scratch index bypasses the `real::pid` seam | exact, sweeping claim verified | introduced | **would-fix (confirmed by history)** | ✅ local |

## Card by card

### 1 · #1629 r1 c1 → defensible-strict
- **Accuracy:** `bare_call.rs:77`, `:115` and `:132` are exact. Fix commit `2d2f5c6cc` really says `bindings` "misses [the parameter] on the call's line" and that "Master's top-level path has the same-line parameter gap … this commit leaves it."
- **Attribution:** The second detector is new in this delta. The top-level gap was already on master and the author explicitly deferred it.
- **Grade:** The finding is true: the delta adds a second, cruder parameter check instead of fixing `swift_walk`. But the scan only errs toward showing the picker, and r2 raised the same finding with the same target as 🟡 ("Mergeable as-is"); the scan is still unchanged at HEAD.
- **Safety:** Risky. It means editing the shared Swift scope walker, changing top-level behavior beyond the bug, and re-running the Swift d-bench. merl's own `implementer.md` already routes this kind of card to an issue: "A card about code your change did not touch becomes an issue, not a fix."

### 2 · #1614 r1 c1 → defensible-strict
- **Accuracy:** `kotlin_chain.rs:147`, `jvm_rebound.rs:396` and `:464` are exact, and the regex is byte-identical. The sketch's "same as scala_rebound's import" is false: `scala_rebound.rs:4` imports only `blanked`.
- **Attribution:** Introduced by this delta.
- **Grade:** Real duplication, but internal to `search` and on a rarely-hit Kotlin path. About ten other cards in this corpus rate the same "second recognizer next to an existing one" class 🟡, and r2 on this delta didn't flag it.
- **Safety:** Swapping to `lambda_binders(…, false)` would also run its JAVA and CASE regexes, and `lambda_open_at` counts `(` and `[` depth where the new closure doesn't. The swap could change which lambda is chosen, so it's churn on the fix's own code.

### 3–4 · #1614 Rust `declares_mod` card (r1 c2, r2 c1) → would-fix, and the swing vote
- **Accuracy:** The core claim holds. There are 6 sites that map a `declares_mod` hit to `self` (`rust.rs:456`, `:953`, `chain.rs:1235`, `sysroot.rs:348`, `used.rs:132`, `:198`). The new column-0 regex is an inline copy of `declares_mod`'s pattern.
  - r1 cites `:953` for a line that is really `:954`.
  - r2 says `used.rs:132` has "neither guard", which is wrong. Its only `None` caller (`rust.rs:947`) is gated on `rust_inline_mod(..).is_none()`, and `used.rs:123` requires a column-0 `use`. It lacks only the column-0 declaration check.
- **Attribution:** Made worse by the delta. It changed the rule at one site and added a third variant of it.
- **Grade:** The fix commit states a general Rust rule, then applies it only in `rust_crate_path`, while `rust_resolve` in the same file does the same `self::` mapping with half the guard; both runs caught this. The next commit on the branch, `0bd544cb4`, created nearly the card's exact helper (`file_level_mod` beside `declares_mod`). But that commit cites clippy's line limit, and no other site was ever routed through the helper, even by HEAD.
- **Safety:** Unsafe as literally written ("all six sites must call it").
  - `sysroot.rs:348` has no cursor line, and `chain.rs:1235` checks two different lines.
  - The column-0 check has its own misses, by my reasoning rather than a run: a `mod x;` indented inside a `cfg_if!` block would start showing the picker instead of jumping.
  - Safe if narrowed to extracting the helper, with the other five sites filed as an issue.

### 5 · #1607 r2 c1 → defensible-strict
- **Accuracy:** `background.rs:335-340` and `tutor.rs:81` are exact, and `card_key` is indeed called first in `key_at` (`keys.rs:11`). The drift claim is confirmed by the fix commit: "with the tutor's card up the card took that key and the answer was lost". There's even a fourth copy of the mode/picker check the card missed, at `keys.rs:98`.
- **Attribution:** Mostly not this fix. The fake-`d`-keypress design and its gate came from the PR's earlier commits; the fix added the minimal third condition.
- **Grade:** A real hazard with drift already demonstrated, but it targets the PR's original design rather than anything the fix introduced. r1 didn't see it, the merged #1607 (`afa6c1f3d`) kept the gate as is, and the proposed `d_reaches_define()` conflates "is the app free for the tutor" with "does `d` reach `define()`".
- **Safety:** Risky. It rewires the editor's input router, which the delta didn't touch, and could break the very late-answer behavior the fix just repaired.

### 6 · #1565 r2 c1 → would-fix, confirmed by history
- **Accuracy:** Exact, including the sweeping claim. Every non-test scratch file in `git.rs` (`:480`, `:503`, `:1191`) uses `crate::real::pid()` under `<git-dir>/merl`. `real::pid()` returns `1` on wasm, and `web.rs:121` reaches `Review::open` from the browser. One slight over-reach: AGENTS.md (`:66-73`) mandates the `real.rs` seam, not the `<git-dir>/merl` location.
- **Attribution:** Introduced by this fix delta (`8ee3fce31`).
- **Grade:** The very next master commit, `581bf91f8` (#1566), says: "#1565 made changed_in copy the index into std::env::temp_dir(), which WASI does not support: the site's quest panicked at start … and site.yml's build failed on master." The card named that exact seam and browser entry point while staying structural, as the skill requires.
- **Safety:** Safe: it edits only code this delta added and uses existing helpers (`dirs()`, `real::pid()`). One caveat: the new `rev-parse --git-path index` call would still need the browser's git replay re-recorded. The maintainer's actual fix, splitting `changed_in` so the wasm build keeps the plain diff, avoided both problems.

## Final verdict

- **Would-fix deltas:** 2/17 (11.8%). **Would-fix runs:** 3/34.
- **🟠 cards:** 3 would-fix, 3 defensible-strict, 0 false-claim.
- **Agreement between runs:** only #1614 drew 🟠 in both runs. The one confirmed real defect, #1565, was caught by 1 of 2 runs; r1 gave it 🟢 and even scored "HOUSE" green.

**This clears the bar for 1 bounded reshape commit, with four caveats:**
- **Thin margin:** the 95% interval on 2/17 is roughly 3–34%, and relabelling #1614 flips the result.
- **Without the guard:** 2 of the 5 🟠 runs (#1629 r1, #1607 r2) would have committed churn into shared code the fix never touched. #1614 r1 would have bundled a good reshape with a churning one.
- **With the guard:** the only substantial pre-merge win in this sample is #1565. #1614's guarded reshape is roughly the helper extraction the maintainer did anyway, plus an issue for the other sites.
- **Why reshape still beats report-only:** merl auto-merges, and #1565 broke master's site build. In a night batch, a report-only card would just be one more line in the morning report.

## Re-read mode tweaks, from what these runs did

The skill has no re-read mode today; the harness ran the full review on `pre..post`.

1. **Tag each card as introduced, worsened, or pre-existing** relative to `git diff pre..post`. Only introduced or worsened findings may be 🟠; pre-existing ones become 🟡 plus an issue. #1629 r1 leaned on a gap the commit had explicitly deferred, and #1607 r2's gate predates the fix.
2. **Scope the target shape to the delta.** A reshape may edit only functions the delta touched, plus at most one new helper beside them; everything else becomes an issue. This puts merl's existing `implementer.md` rule into the skill. Also allow one concern per commit: #1614 r1 would have mixed its Kotlin and Rust reshapes in one commit.
3. **Reshapes must preserve behavior, except in code the delta itself added.** Spreading a stricter rule to other sites (#1614's literal target) is a new fix that needs its own failing test and bench run.
4. **Drop "a known trade-off is evidence" in re-read mode** for gaps the fix explicitly deferred that already existed. That rule is what turned #1629's "this commit leaves it" into a 🟠.
5. **Pin the 🟠/🟡 line for duplication.** 🟠 only when:
   - the delta changed a rule in one copy while other copies stay unchanged (#1614), or
   - the delta bypasses a documented seam on a reachable path (#1565).

   A second recognizer that only errs toward the picker, or a hand-kept list the fix extends by one entry, stays 🟡. Today identical findings split between the two: #1629 r1 vs r2; #1607 r1's `tutor::fresh` list 🟡 vs r2's gate 🟠; and #1574 r1 rated "rule applied at one of four comparisons" 🟡 while #1614 drew 🟠 twice.
6. **Recall check for new OS/runtime calls.** When the delta adds direct process, env, filesystem, thread or clock calls, grep for the repo's seam module and AGENTS.md platform rules. Then trace which build targets reach the touched function.
7. **Better harness input.** Pass the re-read the review cards the fix answered (the commits cite "Punchcard's fifth finding" and "review #3 #6 #8") instead of the whole epic body. #1614's fix commit is tagged #1610, and its child landed in #1610's merge (`37d659483`), so that run was likely described with the wrong PR body.
