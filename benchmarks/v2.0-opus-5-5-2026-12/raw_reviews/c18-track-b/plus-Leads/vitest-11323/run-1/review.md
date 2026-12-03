## 🟡 Ship with care.

Nothing here blocks the merge, because the common case (no token file yet) now settles on a single token. Finding #1 is the half of the fix that is still missing, and it is worth closing in this same PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | Recovering from an empty token file goes back to last-writer-wins, so concurrent runs still disagree on the token | `packages/vitest/src/node/config/apiToken.ts:64` |
| 2 | 🟡 DESIGN | The loser-adopts-winner path and the contended recovery have no test | `packages/vitest/src/node/config/apiToken.ts` |

---

### 🟡 1 · Recovering from an empty token file goes back to last-writer-wins, so concurrent runs still disagree on the token

`packages/vitest/src/node/config/apiToken.ts:64` · When the token file exists but is empty, every concurrent process overwrites it with its own token. Some of them then hand the browser a token the file no longer holds, which brings back the 60s handshake hang that #11315 is about.

When the file is already there, `linkSync` fails with `EEXIST` for every process. The code then reads the file, finds nothing, and falls through to a plain write. That is the same unguarded `writeFileSync` the PR removes from the main path:

```ts
const winner = readPublishedToken(tokenPath)
if (!tokenCreated && !winner) {
  writeFileSync(tokenPath, `${token}\n`, { mode: 0o600 })   // ← every process seeing '' gets here; nothing refuses the second writer
  tokenCreated = true                                         // ← each one keeps its own token
}
```

I ran 12 processes calling the head `resolveTokenFromPath` at the same instant against a pre-existing empty file. For comparison, I also ran them against a missing file:

```console
$ run.sh <probe> 6 empty      # distinct tokens returned / processes whose token ≠ file
round 1: distinct/mismatching-file: 2 1
round 2: distinct/mismatching-file: 2 2
round 3: distinct/mismatching-file: 3 2
round 4: distinct/mismatching-file: 2 1
round 5: distinct/mismatching-file: 3 2
round 6: distinct/mismatching-file: 2 1
$ run.sh <probe> 4 absent
round 1: distinct/mismatching-file: 1 0
...
```

The fallback for errors other than `EEXIST` at `apiToken.ts:58` is `renameSync`, which also overwrites unconditionally. I found this by reading the code, not by running it. On a filesystem without hard links, that brings back the clobbering race the description argues against.

> 🔧 **Fix:** Replacing a missing, empty, or truncated file must elect exactly one winner, just as first creation does. Every process must return the token the file holds afterwards, and the single-process regeneration of an empty file must keep working.

---

### 🟡 2 · The loser-adopts-winner path and the contended recovery have no test

`packages/vitest/src/node/config/apiToken.ts` changes, and none of the new tests reach these cases:

| Case | Input | Expected |
|---|---|---|
| `linkSync` loses to a published token | the token file appears with content between the first read and the link (fs stubbed so `linkSync` throws `EEXIST` after another writer published) | returns the file's token with `tokenCreated: false`, and the file is unchanged |
| concurrent recovery from an empty file | several processes start at once against a zero-length token file | every process returns one token, which equals the file's contents |
| `linkSync` fails with something other than `EEXIST` | `linkSync` stubbed to throw `EPERM` | the token is still published, it matches the return value, and no pending file is left behind |

> 🔧 **Fix:** Each row needs a test that goes red with the change reverted or the race reintroduced, and the existing five cases must keep passing.
