## 🟠 Ship after #1.

Fix #1 before merging. If processes start together while the token file is empty, they still end up with different tokens, which is the outcome this PR exists to prevent. #2 is a missing test and can land in the same PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | The empty-file repair path overwrites the file blindly, so racing processes still split on different tokens | `packages/vitest/src/node/config/apiToken.ts:64` |
| 2 | 🟡 DESIGN | The loser-adopts-winner path has no test | `packages/vitest/src/node/config/apiToken.ts` |

---

### 🔴 1 · The empty-file repair path overwrites the file blindly, so racing processes still split on different tokens

`packages/vitest/src/node/config/apiToken.ts:64` · When the token file already exists but is empty, every racing process overwrites it with its own token. Each one returns `tokenCreated: true` with a token the file may no longer hold.

An empty file makes `linkSync` fail with `EEXIST`, and re-reading it still finds nothing. Every process then reaches this unconditional write in `resolveTokenFromPath`:

```ts
  const winner = readPublishedToken(tokenPath)
  if (!tokenCreated && !winner) {
    writeFileSync(tokenPath, `${token}\n`, { mode: 0o600 })   // ← no single winner: last writer wins
    tokenCreated = true                                        // ← every racer believes it created the token
  }
```

The empty state is easy to reach. The file lives in the user data directory, which every project and every vitest version on the machine shares. An older vitest still uses create-then-write, so it leaves the file empty for a moment, and a crash during that write leaves it empty for good. `writeFileSync` here truncates before it writes, so one repair empties the file again for the next process.

I ran 12 processes against a pre-existing zero-length file, using the head `resolveTokenFromPath` with only `pathe` swapped for `node:path`. This is what it printed:

```
round 0: distinct tokens=2, processes holding a token not on disk=1, tokenCreated=true count=2
round 4: distinct tokens=3, processes holding a token not on disk=2, tokenCreated=true count=3
round 5: distinct tokens=4, processes holding a token not on disk=3, tokenCreated=true count=4
rounds with disagreement: 6/8
```

Each losing process with `ui && open` opens `?token=<its token>`, so the browser stores a cookie that doesn't match the file. On the next run, the clean-URL flow in `resolveConfig.ts` is rejected until the user re-opens the printed URL. The description rules out `renameSync` because it creates this same mismatch, yet the `renameSync` fallback at line 58 brings it back whenever `linkSync` fails with anything other than `EEXIST`, for example on a filesystem without hard links.

> 🔧 **Fix:** Every publish path, including empty-file repair and the no-hard-link fallback, must let exactly one process's token win and make every other process adopt it. A fresh directory and an already-published token must keep working as they do now.

---

### 🟡 2 · The loser-adopts-winner path has no test

`packages/vitest/src/node/config/apiToken.ts` changes, and no test reaches this case:

| Case | Input | Expected |
|---|---|---|
| another process publishes between the initial read and `linkSync` (the `EEXIST` branch with a valid winner) | several processes call `resolveTokenFromPath` on the same missing path at once | every process returns the same token, which matches the file; exactly one returns `tokenCreated: true` |

> 🔧 **Fix:** This case needs a test that fails when the change is reverted. The five new sequential tests should keep passing.
