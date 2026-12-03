## 🟡 Ship with care.

Nothing here blocks the merge. The link-based publish fixes the race the issue reports, but both fallback branches still publish by overwriting, and the branch where a process loses the race and adopts the winner's token has no test. Both are worth closing in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The two fallback branches still overwrite the token, so processes can again disagree on it | `packages/vitest/src/node/config/apiToken.ts:54` |
| 2 | 🟡 DESIGN | The race-loser and fallback branches have no test | `packages/vitest/src/node/config/apiToken.ts` |

---

### 🟡 1 · The two fallback branches still overwrite the token, so processes can again disagree on it

`packages/vitest/src/node/config/apiToken.ts:54` · When two runs hit either fallback branch at the same time, one of them keeps a token that is no longer in the file. That run's browser client fails the handshake and waits out the 60s timeout, which is exactly the hang this PR fixes.

The description rejects `renameSync` because "it clobbers, and then the process that lost the race keeps a token the file no longer holds". Yet any `linkSync` error other than `EEXIST` falls through to that same `renameSync`:

```ts
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'EEXIST') {
      tokenCreated = false
    } else {
      renameSync(pendingPath, tokenPath) // ← clobbers; the last process to rename wins the file, and earlier ones return a different token
    }
```

`EPERM` and `ENOTSUP` are the errors you get where hard links aren't supported. That can happen on the second candidate path, `node_modules/.vitest` in the workspace, when the workspace sits on an exFAT, SMB or some FUSE mount. On those filesystems, two runs starting at once fall back to last-writer-wins.

The empty-file recovery branch a few lines below has the same gap, using a plain truncate-and-write:

```ts
  const winner = readPublishedToken(tokenPath)
  if (!tokenCreated && !winner) {
    writeFileSync(tokenPath, `${token}\n`, { mode: 0o600 }) // ← no check stops a second recovering process from overwriting this
    tokenCreated = true
  }
```

The token file lives in a per-user directory (`getUserDataDir()/vitest`), so every project and every installed vitest version on the machine shares it. An older vitest still creates the file with a non-atomic `writeFileSync`. A file left empty by that write, or by a crash, sends every concurrent new-version run into this branch, and each one returns its own UUID. Nothing in either branch makes the second concurrent writer fail. That means "every process agrees on one token" holds only on the main path.

> 🔧 **Fix:** Every path that publishes the token must refuse a second concurrent publisher, or re-read the file after writing and return whatever it holds, so that the returned token always equals the file's contents. The first run must still create the token, and an existing non-empty token must still be reused unchanged.

---

### 🟡 2 · The race-loser and fallback branches have no test

The `packages/vitest/src/node/config/apiToken.ts` changes add three branches. The new tests reach only the empty-file path and the single-process create path:

| Case | Input | Expected |
|---|---|---|
| Another process publishes between the read and the link (the core of the fix) | `tokenPath` absent at the first read, then a non-empty token written before `linkSync` runs, for example by wrapping `linkSync` | returns the token already in the file, `tokenCreated: false`, and the file is left unchanged |
| `linkSync` fails with something other than `EEXIST` | `linkSync` throwing `EPERM` | the returned token equals the file's contents and no pending file remains |
| Concurrent first runs | several processes calling `resolveTokenFromPath` on one fresh path | all return the same token, and it matches the file |

> 🔧 **Fix:** Each row needs a test that fails with the change reverted, or with the `EEXIST` branch removed. The existing reuse, empty-file and no-leftover-files cases must keep passing.

---

I didn't run any tests: the checkout has no `node_modules`, so everything above comes from reading the code, not from runs. The scratch worktrees I created have been removed.
