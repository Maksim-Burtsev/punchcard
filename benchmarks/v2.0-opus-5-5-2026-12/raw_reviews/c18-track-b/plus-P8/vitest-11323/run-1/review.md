## 🟠 Ship after #1.

Finding #1 must be fixed before merge: the branch that repairs an empty token file can still leave concurrent processes holding different tokens. #2 and #3 are error paths worth closing in this PR, and #4 covers tests that are missing.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Repairing an empty token file brings back the clobbering write, so concurrent processes still disagree | `packages/vitest/src/node/config/apiToken.ts:64` |
| 2 | 🟡 DESIGN | When hard links fail, the code falls back to the clobbering rename the PR rejects | `packages/vitest/src/node/config/apiToken.ts:54` |
| 3 | 🟡 DESIGN | A token that can't be read is treated as "no token" and overwritten | `packages/vitest/src/node/config/apiToken.ts:29` |
| 4 | 🟡 DESIGN | The single-winner publish and the loser's adoption have no test | `packages/vitest/src/node/config/apiToken.ts` |

---

### 🔴 1 · Repairing an empty token file brings back the clobbering write, so concurrent processes still disagree

`packages/vitest/src/node/config/apiToken.ts:64` · When several Vitest processes start while the token file is empty, they can return different tokens, and the websocket handshake then rejects the ones that don't match. That is the 60-second hang from #11315.

An empty file already exists, so every racer's `linkSync` fails with `EEXIST`. Each racer re-reads the file, finds it empty, and falls through to a plain truncate-and-write at `apiToken.ts:64`. Nothing refuses the second writer here:

```ts
  const winner = readPublishedToken(tokenPath)
  if (!tokenCreated && !winner) {
    writeFileSync(tokenPath, `${token}\n`, { mode: 0o600 }) // ← every racer writes its own token; last writer wins
    tokenCreated = true
  }
```

A process can also read the file between two of these writes. It then adopts a token that a later writer overwrites, and returns `tokenCreated: false` with a token the file no longer holds. That token reaches `rootConfig.api.token` at `resolveConfig.ts:1181`. Meanwhile `packages/ui/vite.config.ts:100` reads the file again and injects whatever it holds now.

I ran head's real `resolveTokenFromPath` in 8 node processes with a shared start time, against a pre-created empty file, three times. In one trial, one process returned `{"token":"f2bc9725…","tokenCreated":true}` while the file and the other 7 processes held `8bd10a87…`. Both other finders reproduced the same split independently, including a loser that adopted a token which was overwritten afterwards.

An empty file is the exact input this PR describes. It appears when an older Vitest's `writeFileSync` is half-done, since the user-data token path is shared across projects and versions, and when a write crashes partway.

> 🔧 **Fix:** Replacing an empty or partial file must also be refused to every writer but one, and the losers must adopt the stored token, as the fresh-path branch does. With 8 concurrent processes on an empty file, all must return the same token, and that token must match the file.

---

### 🟡 2 · When hard links fail, the code falls back to the clobbering rename the PR rejects

`packages/vitest/src/node/config/apiToken.ts:54` · On a filesystem without hard links, every racer renames its own token over the file and returns `tokenCreated: true`. Concurrent runs get mismatched tokens, the same failure #1 describes.

Any link error other than `EEXIST` sends the code to `renameSync` at `apiToken.ts:54`:

```ts
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'EEXIST') {
      tokenCreated = false
    } else {
      renameSync(pendingPath, tokenPath) // ← ENOTSUP/EPERM: overwrites whoever published first
    }
```

The PR description rejects `renameSync` for exactly this reason: "it clobbers, and then the process that lost the race keeps a token the file no longer holds". A finder mounted a FAT32 image, where `linkSync` fails with `ENOTSUP`, and ran 8 concurrent processes on a fresh path three times. In those trials, 7, 3 and 7 of the 8 processes returned a token that did not match the file. The fallback path `<workspace>/node_modules/.vitest` sits on that filesystem whenever the workspace does. Examples are exFAT drives and some network or container mounts.

> 🔧 **Fix:** Where links aren't supported, publishing must still refuse a second writer, or fail honestly so `resolveApiToken` moves on to its next path. It must never silently overwrite. Publishing on filesystems that support links must keep working as it does now.

---

### 🟡 3 · A token that can't be read is treated as "no token" and overwritten

`packages/vitest/src/node/config/apiToken.ts:29` · If the stored token can't be read but can be written, it is replaced with a new one. Servers already running keep the old token, and browser cookies issued for it stop working.

`readPublishedToken` turns every read error into the same answer as an empty file:

```ts
function readPublishedToken(tokenPath: string): string | undefined {
  try {
    return readFileSync(tokenPath, 'utf-8').trim() || undefined
  } catch {
    return undefined // ← EACCES/EBUSY reads as "nothing published"
  }
}
```

The link then fails with `EEXIST`, the re-read at line 64 fails the same way, and line 66 overwrites the file (the write shown in #1). On base, the `readFileSync` that follows `existsSync` threw instead. `resolveApiToken` then fell back to the second path and left the stored token alone.

Two finders ran this against a write-only (`chmod 200`) file containing `valid-old-token`. Base threw `EACCES`. Head returned `{"token":"3e5e2fbe…","tokenCreated":true}`, and the file now held the new token. A file that is fully unreadable, or a directory, still throws on both versions.

> 🔧 **Fix:** Only a file that is missing or blank should count as "no token". Any other read failure must still reach `resolveApiToken`'s fallback, as it did before, and must leave the stored token untouched.

---

### 🟡 4 · The single-winner publish and the loser's adoption have no test

`packages/vitest/src/node/config/apiToken.ts` changes, and no test in `test/unit/test/api-token.test.ts` reaches these cases:

| Case | Input | Expected |
|---|---|---|
| link publishes once and doesn't clobber | N real child processes resolving the same fresh path at the same moment | every process returns the same token, that token matches the file, and exactly one returns `tokenCreated: true` |
| an `EEXIST` loser adopts the stored token | the same concurrent run, checking the losers | losers return `{ token: <file contents>, tokenCreated: false }` |

A finder replaced `linkSync` with `renameSync` in a throwaway copy, and every assertion the new tests make still held. The current tests don't separate the change's core mechanism from the design it rejects.

> 🔧 **Fix:** Each row needs a test using real processes (the repo's AGENTS.md forbids mocking) that goes red with the link publish reverted. The existing reuse and empty-file tests must keep passing.

---

I reviewed this as a design review (Punchcard), not a hunt for bugs. Nothing was posted, and the project's test suite was not run. No `node_modules` are installed, so every run above used the real `apiToken.ts` under Node 26 with `pathe` and `vite` stubbed. The scratch worktrees and the FAT32 image have been removed.
