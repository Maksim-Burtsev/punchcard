## 🟠 Ship after #1.

Finding #1 must be fixed before merge. When processes start against an empty token file, they can still end up with different tokens, which is the same hang the PR sets out to fix. #2 covers the missing tests and belongs in this PR too.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | The empty-file recovery path brings back the overwrite race, so concurrent processes still disagree on the token | `packages/vitest/src/node/config/apiToken.ts:64` |
| 2 | 🟡 DESIGN | The race-resolution branches have no test | `packages/vitest/src/node/config/apiToken.ts` |

---

### 🔴 1 · The empty-file recovery path brings back the overwrite race, so concurrent processes still disagree on the token

`packages/vitest/src/node/config/apiToken.ts:64` · If several processes find an empty or whitespace-only token file at the same time, each one writes its own token over it. Every process except the last writer keeps a token the file no longer holds, and its browser run sits on the websocket timeout.

An empty file makes `linkSync` fail with `EEXIST` for every process. Each one then reads empty contents again and falls through to a plain write at `apiToken.ts:64`:

```ts
  const winner = readPublishedToken(tokenPath)
  if (!tokenCreated && !winner) {
    writeFileSync(tokenPath, `${token}\n`, { mode: 0o600 })   // ← last-write-wins; nothing refuses the second writer
    tokenCreated = true
  }

  try {
    chmodSync(dir, 0o700)
    chmodSync(tokenPath, 0o600)
  } catch {}
  return { token: (tokenCreated ? token : winner) ?? token, tokenCreated }   // ← returns its own token without checking the file
```

The description says this exact case is handled ("a partial or truncated file is regenerated"). An empty file is a real starting state: an older vitest that crashed between creating and writing the file leaves one, and the user-data path is shared across projects and vitest versions.

I ran the real head `apiToken.ts` (with `pathe` swapped for `node:path`) in 12 processes released at the same instant, 10 rounds each:

```
absent: 0/10 rounds had a process holding a token the file does not hold
round 4: distinct=2 created=2 mismatchWithFile=1
round 8: distinct=5 created=5 mismatchWithFile=4
round 9: distinct=3 created=3 mismatchWithFile=2
empty: 4/10 rounds had a process holding a token the file does not hold
```

The fix works for an absent file and fails for an empty one. The fallback for any other `linkSync` error at `apiToken.ts:58` has the same flaw. This reading was not executed. On a filesystem without hard links, `renameSync(pendingPath, tokenPath)` replaces the file and still returns this process's own token, which is the outcome the description gives as the reason not to use rename.

> 🔧 **Fix:** Every way out of `resolveTokenFromPath` must return the token the file holds after publishing, and the empty-file and link-failure paths need the same refusal of a second writer that the absent-file path now has. A file that is already valid must still be read without being rewritten.

---

### 🟡 2 · The race-resolution branches have no test

`packages/vitest/src/node/config/apiToken.ts` adds a winner/loser protocol, but all five new tests run one process with no competitor, so these cases go untested:

| Case | Input | Expected |
|---|---|---|
| A loser adopts the stored token | `tokenPath` gets published by someone else between the first read and `linkSync` (`EEXIST`) | returns the other token with `tokenCreated: false`; the file is unchanged |
| Concurrent recovery from an empty file | several processes start against a zero-length `tokenPath` | all return the same token, and it equals the file contents |
| `linkSync` fails with something other than `EEXIST` | `linkSync` throws `EPERM` | the returned token equals the file contents and no pending file is left behind |

> 🔧 **Fix:** Each row needs a test that fails against the current head, while the five existing single-process tests keep passing.
