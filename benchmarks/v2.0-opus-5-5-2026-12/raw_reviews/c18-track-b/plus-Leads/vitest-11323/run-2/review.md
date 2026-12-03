## 🟡 Ship with care.

Nothing here blocks the merge. In two cases, though, the fix falls back to the old last-writer-wins write, and its test file never runs the concurrent path the PR is fixing. Both are worth closing in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | Both fallback paths go back to the clobbering write, so two processes can still disagree on the token | `packages/vitest/src/node/config/apiToken.ts:54` |
| 2 | 🟡 DESIGN | The single-winner publish has no test that runs a concurrent publisher | `packages/vitest/src/node/config/apiToken.ts` |

---

### 🟡 1 · Both fallback paths go back to the clobbering write, so two processes can still disagree on the token

`packages/vitest/src/node/config/apiToken.ts:54` · In two cases, two processes can each return `tokenCreated: true` with their own UUID while the file holds only one of them. One case is a file system where `linkSync` fails with something other than `EEXIST`. The other is recovering a zero-length token file. Either way, the losing process sits through the 60s handshake timeout that the PR set out to remove.

`linkSync` refuses a second publisher only when it fails with `EEXIST`. Any other link error goes to `renameSync`, which the description itself rejects because it "clobbers":

```ts
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'EEXIST') {
      tokenCreated = false
    } else {
      renameSync(pendingPath, tokenPath) // ← no hard-link support: last rename wins, both callers keep tokenCreated = true
    }
```

The recovery path for an empty or whitespace-only file is the plain `writeFileSync` this PR replaces:

```ts
  const winner = readPublishedToken(tokenPath)
  if (!tokenCreated && !winner) {
    writeFileSync(tokenPath, `${token}\n`, { mode: 0o600 }) // ← every process that saw '' writes its own token
    tokenCreated = true
  }
```

Suppose a zero-length file is already there, for example left by a crash or by a pre-PR vitest that shares the user-data token path. Every process that starts concurrently reads `''`, gets `EEXIST` from the link, reads `''` again, and overwrites the file. That is the same lost update the description measured, just moved to the case that is supposed to repair it. I traced this by reading the code. I did not run it, because the checkout has no installed dependencies.

> 🔧 **Fix:** Regenerating a missing, empty, or truncated file, and publishing on a file system without hard links, must both end with exactly one stored token that every concurrent caller returns. A lone process must still regenerate an empty file and return the token it wrote.

---

### 🟡 2 · The single-winner publish has no test that runs a concurrent publisher

In the new tests for `packages/vitest/src/node/config/apiToken.ts`, every call runs alone against a file that is already settled. None of them reaches the `EEXIST` branch or the empty-file recovery branch:

| Case | Input | Expected |
|---|---|---|
| the loser of the link race adopts the winner's token | the token file gets valid contents after the first read and before `linkSync` (several processes, or a stubbed `fs`) | returns the file's token with `tokenCreated: false` and leaves no pending file behind |
| concurrent recovery of an empty file | a zero-length token file and two or more callers resolving at the same time | every caller returns the same token, and it matches the file on disk |
| an empty file is replaced by a matching token | a zero-length token file and one caller | the returned token equals the file's trimmed contents, not only `!== ''` |

> 🔧 **Fix:** Each row needs a test that goes red with the change reverted. The existing reuse and no-intermediate-files cases must keep passing.
