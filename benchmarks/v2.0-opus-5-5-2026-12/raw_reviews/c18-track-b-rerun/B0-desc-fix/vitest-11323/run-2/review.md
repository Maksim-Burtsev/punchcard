## 🟡 Ship with care.

Nothing here has to block the merge, because the change is strictly better than the base code, which hands every process `''` when the token file is empty. Still, #1 is the same token mismatch this PR sets out to fix, coming back through its recovery path, and it should ideally be closed in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | Regenerating an empty token file skips the single-winner publish, so concurrent processes disagree again | `packages/vitest/src/node/config/apiToken.ts:64` |
| 2 | 🟡 DESIGN | The link-race behaviour this PR exists for has no test | `packages/vitest/src/node/config/apiToken.ts` |

---

### 🟡 1 · Regenerating an empty token file skips the single-winner publish, so concurrent processes disagree again

`packages/vitest/src/node/config/apiToken.ts:64` · If an empty token file is already on disk and several Vitest processes start together, some of them return a token the file doesn't hold. Their browser client then fails the handshake and waits out the 60s timeout, which is the hang described in #11315.

Every process that finds the empty file gets past the first read. It then hits `EEXIST` on `linkSync`, because the empty file still sits at `tokenPath`. Each one lands in the recovery branch at `packages/vitest/src/node/config/apiToken.ts:64`, which publishes with a plain, clobbering write:

```ts
  const winner = readPublishedToken(tokenPath)
  if (!tokenCreated && !winner) {
    writeFileSync(tokenPath, `${token}\n`, { mode: 0o600 })   // ← every loser that still sees '' overwrites
    tokenCreated = true                                       // ← and keeps its own token
  }
```

`writeFileSync` truncates the file before it writes. That re-opens the empty-file window for any process doing this read at the same moment, so the problem keeps itself going until the processes stop overlapping.

I copied lines 29–75 verbatim into a standalone script, with `pathe` swapped for `node:path`. I then started 12 processes at the same instant against a freshly emptied token file, over 30 rounds. Three rounds ended with processes disagreeing:

```console
round 10: 3 distinct tokens, 2 procs disagree with file
round 13: 2 distinct tokens, 1 procs disagree with file
round 19: 2 distinct tokens, 2 procs disagree with file
```

The description promises both that "a partial or truncated file is regenerated" and that "every process agrees on one token". On this path you get only the first.

The non-`EEXIST` fallback at `apiToken.ts:58` (`renameSync`) has the same flaw on any filesystem that refuses hard links. By the description's own reasoning, that rename "clobbers, and then the process that lost the race keeps a token the file no longer holds".

> 🔧 **Fix:** Replacing an unusable token file has to go through the same exclusive publish as creating one. Exactly one process replaces it, and every other process adopts what ended up on disk. The fresh-file path and the pre-existing-valid-token path must keep working as they do now.

---

### 🟡 2 · The link-race behaviour this PR exists for has no test

`packages/vitest/src/node/config/apiToken.ts` changes, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| Losing the link race | a valid token file appears after the first read but before `linkSync` (e.g. stub the first read to miss, or run several processes) | returns the token stored on disk with `tokenCreated: false`, and no pending file is left behind |
| Concurrent recovery from an empty file | several processes start against a zero-length token file | every process returns the same token, and it matches the file contents |
| Hard links unsupported | `linkSync` fails with something other than `EEXIST` (e.g. `EPERM`) | the token is still published, the file matches the returned token, and no pending file is left behind |

> 🔧 **Fix:** Each row needs a test that goes red with the change reverted. Right now only the empty-file and whitespace-file tests in `test/unit/test/api-token.test.ts` cover the read half. Nothing pins the atomic-publish half.

---

I didn't run the repo's tests: the checkout has no `node_modules` and you asked me not to run the suite. The race in finding #1 comes from the standalone copy described above. I deleted that probe script afterwards and left the repository untouched.
