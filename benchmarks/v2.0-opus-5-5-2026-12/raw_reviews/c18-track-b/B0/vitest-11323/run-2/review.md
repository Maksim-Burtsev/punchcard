## 🟠 Ship after #1.

Fix #1 before merging. When the token file already exists but is empty, concurrent processes still end up holding different tokens, which is the exact bug this PR sets out to fix. #2 (tests) can land in the same PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Regenerating an empty token file reopens the clobber race | `packages/vitest/src/node/config/apiToken.ts:64` |
| 2 | 🟡 DESIGN | The race paths the PR fixes have no test | `packages/vitest/src/node/config/apiToken.ts` |

---

### 🔴 1 · Regenerating an empty token file reopens the clobber race

`packages/vitest/src/node/config/apiToken.ts:64` · If the token file on disk is empty, concurrent processes can still return different tokens, and the losers hang on the 60s websocket timeout.

The fresh-file path is now safe, but the description also says "a partial or truncated file is regenerated". That case reaches the hard link and gets `EEXIST`, because the empty file is still there. It then falls into the recovery branch, which publishes with the plain `writeFileSync` the PR was meant to remove:

```ts
  const winner = readPublishedToken(tokenPath)
  if (!tokenCreated && !winner) {
    writeFileSync(tokenPath, `${token}\n`, { mode: 0o600 })   // ← non-exclusive, truncate-then-write; last writer wins
    tokenCreated = true                                          // ← every racer claims its own token
  }
```

Each racer then returns its own token without checking what the file holds after the write:

```ts
  return { token: (tokenCreated ? token : winner) ?? token, tokenCreated }
```

I ran the head code against a real file system: 12 processes, all started together, against a pre-created zero-length token file. In 3 of 8 rounds the processes returned two different tokens, and some returned a token the file did not hold. The same harness with no pre-existing file was clean in 6 of 6 rounds.

The token directory is per user and shared across projects. So one empty file, left by a crash between create and write or by a full disk, breaks every parallel run until someone deletes it. The `renameSync` fallback for non-`EEXIST` link failures has the same flaw: it overwrites the file and returns its own token without re-reading. That is the mismatch the description gives as the reason to reject `renameSync`.

> 🔧 **Fix:** Replacing an empty or partial file must go through the same single-winner protocol as a fresh publish, and every process must return the token the file holds afterwards. A process that finds an already-valid token must still reuse it without writing.

---

### 🟡 2 · The race paths the PR fixes have no test

`packages/vitest/src/node/config/apiToken.ts` changes. The zero-length and whitespace-only tests go red against the old code. No test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| The `EEXIST` loser adopts the winner's token | The token file is published by another writer between the initial read and `linkSync` | `tokenCreated: false`, and the returned token equals the file's contents rather than the loser's own UUID |
| Concurrent regeneration of an empty file | Several processes call `resolveTokenFromPath` against one pre-existing zero-length file | Every process returns the same token, and it equals the file's contents |
| A link failure other than `EEXIST` | `linkSync` throws something like `EPERM` (a file system without hard links) | The token is published, the returned token matches the file, and no pending file is left behind |

> 🔧 **Fix:** Each row gets a test that fails with the change reverted or with #1 unfixed. The five existing `resolveTokenFromPath` tests keep passing.

Out of scope: the node_modules fallback in `resolveApiToken` swallows the first path's error without logging it. That behaviour predates this change.
