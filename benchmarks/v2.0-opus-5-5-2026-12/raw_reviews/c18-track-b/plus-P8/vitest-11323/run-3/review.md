## 🟡 Ship with care.

You can merge this as is. The new link-based publish works when the token file is missing. When the file is already there but empty, the PR says it is regenerated, but that path uses the same overwriting write the PR rejects. Concurrent processes can still end up with different tokens there. Closing that gap and adding the race test can happen in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | Regenerating an empty token file goes back to the overwriting write, so concurrent processes still disagree | `packages/vitest/src/node/config/apiToken.ts:64` |
| 2 | 🟡 DESIGN | The race the PR fixes has no test | `packages/vitest/src/node/config/apiToken.ts` |

---

### 🟡 1 · Regenerating an empty token file goes back to the overwriting write, so concurrent processes still disagree

`packages/vitest/src/node/config/apiToken.ts:64` · If several Vitest processes start together while the token file exists but is empty, each can return its own token, and only one of those tokens ends up in the file.

When the file exists but is empty, `linkSync` fails with `EEXIST`. The fallback in `resolveTokenFromPath` then writes the token with a plain `writeFileSync`:

```ts
  const winner = readPublishedToken(tokenPath)
  if (!tokenCreated && !winner) {
    writeFileSync(tokenPath, `${token}\n`, { mode: 0o600 })   // ← truncate-then-write, last writer wins
    tokenCreated = true                                         // ← every process here keeps its own token
  }
```

`writeFileSync` first empties the file and then writes it. A second process that reads during that gap sees `''`, takes the same branch, and overwrites the first token. The first process keeps returning a token the file no longer holds. The PR description calls exactly this "the same mismatch in a different place" when it explains why it didn't use `renameSync`.

The `renameSync` fallback a few lines up has the same flaw. It runs on any link error other than `EEXIST`, for example a filesystem without hard links, and rename overwrites too. I found that branch by reading the code; I did not run it.

I tested this with the PR's `resolveTokenFromPath` (`pathe` swapped for `node:path`). Each round started 12 processes held to one shared start time against a token file that was either missing or empty:

```
missing: 0/10 rounds disagree
round 2: distinct=3 matchesDisk=10/12 tokenCreated=3
round 8: distinct=3 matchesDisk=10/12 tokenCreated=3
round 11: distinct=2 matchesDisk=11/12 tokenCreated=2
round 15: distinct=2 matchesDisk=11/12 tokenCreated=2
empty: 4/20 rounds disagree
```

> 🔧 **Fix:** Replacing an empty or truncated file must leave exactly one token, the same way creating a missing file does. Every process that loses should adopt the stored token, and the case where no file exists must keep its 0/N disagreement.

---

### 🟡 2 · The race the PR fixes has no test

`packages/vitest/src/node/config/apiToken.ts` changes, but the new tests run one process at a time. None of them reaches the `EEXIST` branch with a real winner, or the fallback paths:

| Case | Input | Expected |
|---|---|---|
| A process that loses the link race adopts the winner's token | the token file appears after the first read and before `linkSync` (several processes, or a stubbed `fs`) | the loser returns the winner's token with `tokenCreated: false`, and the file holds that token |
| Concurrent regeneration of an empty file | several processes start against a zero-length token file | every process returns one token, and it matches the file |
| Link not supported | `linkSync` throws something other than `EEXIST`, e.g. `EPERM` | the token is published, the returned token matches the file, and no `.vitest-secret-token.*` temp file is left behind |

> 🔧 **Fix:** Each row needs a test that fails with the change reverted. The five existing single-process tests should keep their current assertions.

Out of scope, but worth a look: if `writeFileSync(pendingPath, …)` fails partway (for example on a full disk), it runs before the `try`/`finally`, so the temp file it already created stays in the token directory.
