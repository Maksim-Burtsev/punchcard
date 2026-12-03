## 🟡 Ship with care.

Neither finding blocks the merge. #1 is worth fixing in this PR, because it brings back the token mismatch this PR is meant to remove, though only when the token file is empty or the filesystem can't make hard links. #2 adds the tests for the race itself.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | Both fallback paths still publish the token with an overwriting write, so concurrent processes can disagree again | `packages/vitest/src/node/config/apiToken.ts:64` |
| 2 | 🟡 DESIGN | The race the PR fixes has no test | `packages/vitest/src/node/config/apiToken.ts` |

---

### 🟡 1 · Both fallback paths still publish the token with an overwriting write, so concurrent processes can disagree again

`packages/vitest/src/node/config/apiToken.ts:64` · When several Vitest processes start at once and find an empty token file, each can overwrite it with its own token. Every process except the last writer then holds a token the file doesn't contain, which leads to the rejected handshake and the 60s hang from #11315.

When `linkSync` fails with `EEXIST` but the existing file is empty, the loser repairs it with a plain `writeFileSync` at `apiToken.ts:64`:

```ts
const winner = readPublishedToken(tokenPath)
if (!tokenCreated && !winner) {
  writeFileSync(tokenPath, `${token}\n`, { mode: 0o600 })   // ← truncates and writes; nothing refuses a second writer
  tokenCreated = true                                        // ← every process that got here returns its own token
}
```

That is the same unguarded write the description says was removed. An empty file is also the state the description says the new read side now handles. Such a file can be left by a crash, or by an older Vitest writing the user-data-dir token, which every project on the machine shares. I ran 12 concurrent processes against the head code, starting from a pre-created empty file. In 2 of 8 rounds two processes reported `tokenCreated: true`, and one of them returned a token that didn't match the file. Starting from a missing file, all 6 rounds agreed.

The error path at `apiToken.ts:54` is the second overwriting write. Any `linkSync` error other than `EEXIST` falls through to `renameSync`:

```ts
} catch (error) {
  if ((error as NodeJS.ErrnoException).code === 'EEXIST') {
    tokenCreated = false
  } else {
    renameSync(pendingPath, tokenPath)   // ← the clobbering publish the description rejects
  }
```

On a filesystem without hard links, every process takes this branch. Each one renames over the others and returns `tokenCreated: true`, which is the mismatch the description says `renameSync` causes. I found this by reading the code; I didn't run it.

> 🔧 **Fix:** every way of publishing the token, including repairing an empty file and the no-hard-link case, must leave exactly one winner whose token all processes return; a single process on a missing or empty file must still get a fresh token that matches the file.

---

### 🟡 2 · The race the PR fixes has no test

`packages/vitest/src/node/config/apiToken.ts` changes, but all five new tests run one process at a time, so no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| the loser adopts the winner's token | N processes call `resolveTokenFromPath` on the same missing path at the same moment | every process returns the same token, it equals the file contents, and exactly one reports `tokenCreated: true` |
| an empty file is repaired under concurrency | the same, but starting from a zero-length token file | the same as above |
| `linkSync` fails with something other than `EEXIST` | `linkSync` throwing `EPERM` (the no-hard-link case) | the returned token equals the file contents, and no pending file is left behind |
| repairing an empty file in a single process | a zero-length file, one call | the returned token is not empty **and** equals the file contents, with `tokenCreated: true` (today's test only asserts `not.toBe('')`) |

> 🔧 **Fix:** each row has a test that fails with the change reverted, including the 12-process harness from the description, committed in some form.

---

Probe used for #1: an empty token file, 12 child processes released at the same timestamp, comparing each returned token with the file on disk. It ran against the head file with stub `pathe`/`vite` modules, because the repo has no `node_modules`. It lived in the scratch directory, which has been removed along with the worktrees.
