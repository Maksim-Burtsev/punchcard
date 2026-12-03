## 🟡 Ship with care.

Nothing here blocks the merge. The fix works when the token file doesn't exist yet. Finding #1 shows that the two fallback paths can still leave processes holding different tokens, and #2 lists the tests that would cover the new publish logic. Both are worth closing in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The fallback paths still let the last writer win, so concurrent processes can disagree on the token | `packages/vitest/src/node/config/apiToken.ts:64` |
| 2 | 🟡 DESIGN | The single-winner publish has no test | `packages/vitest/src/node/config/apiToken.ts` |

---

### 🟡 1 · The fallback paths still let the last writer win, so concurrent processes can disagree on the token

`packages/vitest/src/node/config/apiToken.ts:64` · If the shared token file already exists but is empty, concurrent processes can still keep a token the file doesn't hold. Those runs then sit on the 60s connection timeout, which is the bug this PR fixes.

When `linkSync` fails with `EEXIST` and the winner's file reads as empty, the recovery path at `packages/vitest/src/node/config/apiToken.ts:64` overwrites it with a plain write:

```ts
  const winner = readPublishedToken(tokenPath)
  if (!tokenCreated && !winner) {
    writeFileSync(tokenPath, `${token}\n`, { mode: 0o600 })   // ← read-then-write; nothing refuses a second recoverer
    tokenCreated = true
  }
```

Every process that sees the empty file reaches this line. Each one reads the file, decides it is empty and overwrites it. Nothing stops a second process from doing the same, so whichever writes last holds the file and the others keep tokens it no longer contains. The input is realistic because the path is the user data directory (`apiToken.ts:83`), which all projects and all vitest versions on the machine share. An older vitest still creates this file with a non-atomic `writeFileSync`. If it is killed mid-write, or is caught mid-write by a newer process, the newer process sees an empty file. The PR's own tests also treat an empty file as a supported input.

I ran the PR's `resolveTokenFromPath` in 12 concurrent processes against a pre-created empty file, 6 rounds. Two rounds disagreed. With no file present beforehand, all 6 rounds agreed:

```text
# this PR, file pre-seeded empty
round 0: distinct=1 mismatchWithFile=0 created=1
round 1: distinct=1 mismatchWithFile=0 created=1
round 2: distinct=2 mismatchWithFile=1 created=2
round 3: distinct=1 mismatchWithFile=0 created=1
round 4: distinct=1 mismatchWithFile=0 created=1
round 5: distinct=3 mismatchWithFile=2 created=3
```

The non-`EEXIST` branch at `apiToken.ts:58` falls back to `renameSync`. The description rejects that call for this job because it overwrites the existing file, and that's correct. On a filesystem that refuses hard links, every process takes this branch, and the last rename wins in the same way. I traced that branch by reading the code; I did not run it.

> 🔧 **Fix:** replacing an empty or unreadable file, and publishing where hard links aren't available, should also produce exactly one winner, with the losers adopting the stored token. The clean-start path, which already agrees, must keep working.

---

### 🟡 2 · The single-winner publish has no test

`packages/vitest/src/node/config/apiToken.ts` changes the write path, but the new tests only run one process. Nothing reaches the `EEXIST` loser branch, which is what the PR is fixing.

| Case | Input | Expected |
|---|---|---|
| concurrent first creation | several processes call `resolveTokenFromPath` on a missing file at the same moment | every process returns the token in the file, and exactly one reports `tokenCreated: true` |
| concurrent recovery of an empty file | the same, with the file pre-created empty | every process returns the token in the file |
| a loser adopts the winner | the file gets published between this process's read and its `linkSync` | returns the published token with `tokenCreated: false`, and leaves no pending file |

> 🔧 **Fix:** each row has a test that fails if the publish logic is reverted, run with real processes (the repo forbids mocking). The existing single-process tests keep passing.

---

**Notes on the run:**
- The worktree has no `node_modules`, so I couldn't run the vitest test suite. The race probe imported the PR's real `apiToken.ts` directly with Node 26, using small stand-ins for `pathe` and `vite` in a throwaway worktree.
- All scratch worktrees have been removed. I didn't post anything and made no network calls.
