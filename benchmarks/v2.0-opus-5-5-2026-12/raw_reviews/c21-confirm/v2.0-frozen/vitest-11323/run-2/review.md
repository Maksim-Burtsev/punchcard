## 🟡 Ship with care.

Nothing here blocks the merge, and the normal path now gives every process the same token. The recovery path for an empty token file still lets concurrent processes overwrite each other, so close #1 in this PR if you can, together with the tests in #2.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | Regenerating an empty token file brings back the clobbering race | `packages/vitest/src/node/config/apiToken.ts:64` |
| 2 | 🟡 DESIGN | The adopt-the-winner path and the fallbacks have no test | `packages/vitest/src/node/config/apiToken.ts` |

---

### 🟡 1 · Regenerating an empty token file brings back the clobbering race

`packages/vitest/src/node/config/apiToken.ts:64` · If several Vitest processes start while the token file is empty, some of them end up with a token the file doesn't hold, which is the 60s browser stall from #11315.

A file already on disk makes `linkSync` fail with `EEXIST`. Each process then reads the file, gets nothing back, and publishes with a plain write that overwrites whatever is there:

```ts
  const winner = readPublishedToken(tokenPath)
  if (!tokenCreated && !winner) {
    writeFileSync(tokenPath, `${token}\n`, { mode: 0o600 })   // ← no exclusivity: last writer wins
    tokenCreated = true                                       // ← every writer believes it owns the file
  }
```

`writeFileSync` truncates before it writes, so a process that reads during that gap also sees `''` and writes its own token. That is the same check-then-write shape the PR removes from the main path. I calibrated a 12-process harness against base, where 2 of 8 rounds disagreed with the file on a fresh path. On this PR, with a pre-existing empty file, 4 of 20 rounds still left 1 to 3 processes holding a token that didn't match the file, and each of those rounds had 2 to 4 processes reporting `tokenCreated: true`.

An empty file can really be there: the path sits in the per-user data directory that every Vitest install on the machine shares. Older versions still create the file with a plain `writeFileSync`, and a process killed before its write finishes leaves an empty file. The non-`EEXIST` branch has the same flaw, as the code just above shows:

```ts
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'EEXIST') {
      tokenCreated = false
    } else {
      renameSync(pendingPath, tokenPath)   // ← clobbers, the behavior the description rejects for renameSync
    }
```

> 🔧 **Fix:** Replacing an empty or truncated file must also allow only one winner, so every concurrent process returns the token that ends up on disk. A fresh path and a valid published file must keep working as they do now.

---

### 🟡 2 · The adopt-the-winner path and the fallbacks have no test

`packages/vitest/src/node/config/apiToken.ts` changes, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| The loser adopts the stored token (`EEXIST` with a valid file) | The token file is published between the initial read and `linkSync`, e.g. another process links first | The result is `{ token: <stored token>, tokenCreated: false }`, and the file is left unchanged |
| An empty file is regenerated, and the result matches the file | A zero-length or `'\n'` token file | The returned token equals `readFileSync(path).trim()`. The current tests only assert `not.toBe('')` |
| Concurrent recovery from an empty file | N processes call `resolveTokenFromPath` at the same moment on an empty file | Every process returns the same token, and it matches the file |
| `linkSync` fails with something other than `EEXIST` | `linkSync` throws `EPERM`, as on a filesystem without hard links | A token is published, the returned token matches the file, and no `.vitest-secret-token.<pid>.*` file is left behind |

> 🔧 **Fix:** Each row needs a test that goes red with the change reverted. The single-process tests already in `api-token.test.ts` must keep passing.
