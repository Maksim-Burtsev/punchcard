## 🟠 Ship after #1.

Finding #1 must be fixed before merge: the fallback that recovers an empty token file still lets the last writer win, so concurrent starts can still disagree on the token. #2 is the missing concurrency test and should land in the same PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Recovering an empty token file brings back the race this PR closes | `packages/vitest/src/node/config/apiToken.ts:64` |
| 2 | 🟡 DESIGN | The single-winner publish has no test | `packages/vitest/src/node/config/apiToken.ts` |

---

### 🔴 1 · Recovering an empty token file brings back the race this PR closes

`packages/vitest/src/node/config/apiToken.ts:64` · If several Vitest processes start while the token file exists but is empty, more than one of them can end up holding a token that the file does not contain. Their browser client then fails the handshake and waits out the 60s timeout, which is the hang this PR sets out to fix.

When the file is already there but empty, `linkSync` fails with `EEXIST` for every process. Each one then reads `''` back, and each one falls through to a plain overwrite that nothing guards:

```ts
  const winner = readPublishedToken(tokenPath)
  if (!tokenCreated && !winner) {
    writeFileSync(tokenPath, `${token}\n`, { mode: 0o600 })   // ← every process that saw '' writes its own token; the last write wins
    tokenCreated = true                                         // ← and each one reports, and returns, its own token
  }
```

This `writeFileSync` truncates before it writes. That opens another window where the file reads as empty, and any process that reads during it joins the overwrite too.

I ran the head version of `apiToken.ts` in 12 processes that started together, 8 rounds, each round beginning from an empty token file. The only edits were swapping `pathe` for `node:path` and stubbing `searchForWorkspaceRoot`:

```console
round 3: distinct=3 notMatchingFile=3 created=3
round 5: distinct=2 notMatchingFile=1 created=2
rounds with a process holding a token the file does not: 2/8
```

The same harness starting with no file gave 1 distinct token in all 6 rounds. The `linkSync` path is sound; only the recovery path is broken. The PR description says a "partial or truncated file is regenerated" and "every process agrees on one token", and the empty-file case is exactly where those two promises collide.

> 🔧 **Fix:** Replacing an empty or truncated token file must also produce exactly one winner, and every process that loses must return the token the file actually holds. A single process that finds an empty file must still regenerate it and report `tokenCreated: true`.

---

### 🟡 2 · The single-winner publish has no test

`packages/vitest/src/node/config/apiToken.ts` changes, but no test reaches the `EEXIST` branch, where a losing process adopts the winner's token. That branch is the PR's main claim. The new tests only call `resolveTokenFromPath` once each, from a single process.

| Case | Input | Expected |
|---|---|---|
| several processes create the token at once | no token file; N child processes call `resolveTokenFromPath` on the same path together | exactly one reports `tokenCreated: true`, and every returned token equals the file's trimmed contents |

> 🔧 **Fix:** A multi-process test for this case (AGENTS.md rules out mocking) that goes red against the old `existsSync`/`writeFileSync` code. The existing single-process cases keep passing.
