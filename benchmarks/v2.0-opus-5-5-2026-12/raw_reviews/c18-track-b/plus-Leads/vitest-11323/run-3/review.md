## 🟡 Ship with care.

Nothing here blocks the merge. The main path holds: concurrent first starts now agree on one token. But two of the new fallback branches still overwrite the file without checking for another writer, so the "every process agrees on one token" claim breaks there. Close #1 and #2, ideally in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | Two fallback branches overwrite the file, so concurrent processes can still end up with different tokens | `packages/vitest/src/node/config/apiToken.ts:51` |
| 2 | 🟡 DESIGN | No test covers the race the PR fixes | `test/unit/test/api-token.test.ts` |

---

### 🟡 1 · Two fallback branches overwrite the file, so concurrent processes can still end up with different tokens

`packages/vitest/src/node/config/apiToken.ts:51` · This affects machines whose token file is empty, and filesystems that don't support hard links. A process there can keep a token the file doesn't hold. That is the same mismatch that leaves a run stuck on the 60s connection timeout.

The publish step at `packages/vitest/src/node/config/apiToken.ts:51` relies on `linkSync` failing for every process except the first. Any error other than `EEXIST` drops to `renameSync`, which the PR description itself rejected because it overwrites:

```ts
  try {
    // linking fails when another process already published, which keeps a single winner
    linkSync(pendingPath, tokenPath)
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'EEXIST') {
      tokenCreated = false
    } else {
      renameSync(pendingPath, tokenPath)   // ← overwrites; every racer keeps tokenCreated = true
    }
```

The repair branch for an empty file at `packages/vitest/src/node/config/apiToken.ts:64` also skips the exclusive step. Every process that sees the empty file gets `EEXIST`, re-reads an empty file, and does a plain truncate-and-write of its own token:

```ts
  const winner = readPublishedToken(tokenPath)
  if (!tokenCreated && !winner) {
    writeFileSync(tokenPath, `${token}\n`, { mode: 0o600 })   // ← last writer wins, the others return their own token
    tokenCreated = true
  }
```

The return at `packages/vitest/src/node/config/apiToken.ts:74` gives a process that set `tokenCreated` its own token without re-reading the file. I ran 12 real processes per round against the head tree. A missing file agreed every time. A pre-existing empty file disagreed in 1 of 4 rounds. With `fs.linkSync` patched to throw `EPERM`, simulating a filesystem without hard links, all 12 processes disagreed in every round:

```console
$ node probes/race.mjs head missing 12 3
rounds with disagreement: 0 / 3
$ node probes/race.mjs head empty 12 4
{"r":0,"mode":"empty","distinct":2,"created":2,"mismatchVsFile":1,"leftovers":1,"errs":0}
rounds with disagreement: 1 / 4
$ node probes/race_nolink.mjs head missing 12 2
{"r":0,"mode":"missing","distinct":12,"created":12,"mismatchVsFile":11,"leftovers":1,"errs":0}
rounds with disagreement: 2 / 2
```

An empty file can still show up after this change. An older vitest writing the shared user-data-dir token file without the atomic publish can leave one, and so can a crash during such a write. That empty file is the input this branch was added for.

> 🔧 **Fix:** Every branch that publishes the token, including the repair of an empty or truncated file and the path for filesystems without hard links, goes through one step where only the first writer succeeds. Every process returns the token the file actually holds. The current happy path keeps working: a lone process creates the file and the `EEXIST` loser adopts the winner's token.

---

### 🟡 2 · No test covers the race the PR fixes

`packages/vitest/src/node/config/apiToken.ts` changes, and no test reaches these cases. A mutant that writes straight to `tokenPath`, as before this change, passed all five new tests, and so did a mutant where the `EEXIST` loser keeps its own token. Both were run against a copy of the function, not the real module.

| Case | Input | Expected |
|---|---|---|
| the `EEXIST` loser adopts the stored token | a non-empty token is published between the initial read and the `linkSync`, e.g. by mocking `fs` | the result is `{ token: <stored>, tokenCreated: false }` |
| an empty file is actually repaired | a zero-length or `'\n'` token file | the file's contents equal the returned token and `tokenCreated` is `true`. The current tests only assert `token !== ''`, which a version that returns an unpublished UUID also satisfies |
| the link fails with something other than `EEXIST` | `linkSync` throws `EPERM` while the file is missing | exactly one token is published and returned, and no temp file is left behind |

> 🔧 **Fix:** Each row has a test that fails with the corresponding branch reverted, and the five existing tests keep passing.

---

I also checked the temp file name. The `server.fs.deny` entry only matches the exact name `.vitest-secret-token`, and a temp file `.vitest-secret-token.<pid>.<uuid>` could be left behind if the process crashes between `linkSync` and `rmSync`. Reaching it would mean guessing a random UUID, so it didn't make a card.

The base and head worktrees have been removed, and your repository has only its original worktree. Nothing was posted anywhere.
