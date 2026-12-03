## 🟠 Ship after #1.

Fix #1 before merge. The new path that repairs an empty token file still uses a plain overwrite, so concurrent runs can still end up holding different tokens, which is the bug this PR set out to remove. #2 can follow in this PR or the next one.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Repairing an empty token file brings back the race the PR removes | `packages/vitest/src/node/config/apiToken.ts:64` |
| 2 | 🟡 DESIGN | The single-winner publication has no test | `packages/vitest/src/node/config/apiToken.ts` |

---

### 🔴 1 · Repairing an empty token file brings back the race the PR removes

`packages/vitest/src/node/config/apiToken.ts:64` · When a token file exists but is empty, concurrent vitest processes each write their own token. Every process except the last writer then holds a token the file doesn't contain, and its browser run hangs on the websocket timeout.

If the file is empty, `linkSync` fails with `EEXIST`, so the process takes the "loser" branch. The re-read then finds nothing usable and falls back to the same unguarded `writeFileSync` that the PR replaced on the creation path. Here is the fallback at `packages/vitest/src/node/config/apiToken.ts:64`:

```ts
  const winner = readPublishedToken(tokenPath)
  if (!tokenCreated && !winner) {
    writeFileSync(tokenPath, `${token}\n`, { mode: 0o600 })   // ← no exclusivity: every process that sees '' overwrites
    tokenCreated = true                                         // ← and each one claims it created the token
  }
```

Nothing stops a second process that is doing the same repair at the same time. `writeFileSync` truncates the file before writing, so a third process can also read `''` in between and overwrite it again. I ran a probe: the head version of `resolveTokenFromPath`, copied verbatim with `pathe` swapped for `node:path` and run under Node 26. It started 12 processes at once against the same path:

```
== no file
round 1: distinct=1 not-matching-disk=0 created=1
...
round 4: distinct=1 not-matching-disk=0 created=1
== empty file
round 1: distinct=2 not-matching-disk=1 created=2
round 2: distinct=2 not-matching-disk=1 created=2
round 3: distinct=3 not-matching-disk=2 created=3
round 4: distinct=3 not-matching-disk=2 created=3
round 5: distinct=1 not-matching-disk=0 created=1
round 6: distinct=2 not-matching-disk=1 created=2
round 7: distinct=2 not-matching-disk=1 created=2
round 8: distinct=3 not-matching-disk=2 created=3
```

When no file exists, the fix holds. When the file starts empty, 7 of 8 rounds disagree. An empty file is exactly what the old code leaves behind when a process dies between creating the file and writing to it, and the description names it as a state this change regenerates. Because more than one process reports `tokenCreated: true`, `resolveConfig.ts:1189` can also open the UI with a `?token=` the server's file doesn't hold.

> 🔧 **Fix:** Replacing an unusable token file must go through the same single-winner publication as first creation, so that concurrent repairers settle on one token that matches the file and only one reports `tokenCreated`. The existing cases must keep working: a non-empty published token is reused, and a missing file is created once.

---

### 🟡 2 · The single-winner publication has no test

`packages/vitest/src/node/config/apiToken.ts` changes, but the new tests only call `resolveTokenFromPath` from a single process. The `EEXIST`-adopt branch and the rename fallback are never reached.

| Case | Input | Expected |
|---|---|---|
| A process that loses the link race adopts the winner's token | Several processes (or workers) resolve the same missing path at once | They all return one token, it equals the file contents, and exactly one reports `tokenCreated: true` |
| Hard links are unavailable | `linkSync` fails with a code other than `EEXIST` (e.g. `EPERM`) | The token is published through the fallback, the file matches the returned token, and no pending file is left behind |

> 🔧 **Fix:** Each row needs a test that goes red when the corresponding branch is broken or reverted. The five single-process tests already in the diff must keep passing.

---

I didn't run any of the new unit tests in either tree: the checkout has no `node_modules`, so vitest isn't available. The evidence above comes from the standalone probe only.
