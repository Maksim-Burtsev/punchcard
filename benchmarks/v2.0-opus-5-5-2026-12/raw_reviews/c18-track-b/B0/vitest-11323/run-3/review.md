## 🟡 Ship with care.

Nothing blocks the merge: the main path that publishes with a hard link works when several processes start at once. Two fallback branches still let several processes write the token file, a failed read is treated as "no token", and the race has no test. All of these are worth fixing in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | Both fallback branches let several processes write the token file again | `packages/vitest/src/node/config/apiToken.ts:54` |
| 2 | 🟡 DESIGN | A read error is taken to mean "no token", so a valid token gets overwritten | `packages/vitest/src/node/config/apiToken.ts:29` |
| 3 | 🟡 DESIGN | The race this PR fixes has no test | `packages/vitest/src/node/config/apiToken.ts` |

---

### 🟡 1 · Both fallback branches let several processes write the token file again

`packages/vitest/src/node/config/apiToken.ts:54` · When `link` fails for a reason other than `EEXIST`, or the token file is empty, each process writes its own token. Several processes then hold tokens the file does not contain, which breaks the "every process agrees on one token" promise.

The fallback for a failed link at `apiToken.ts:54` is the clobbering `rename` that the description says it rejected:

```ts
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'EEXIST') {
      tokenCreated = false
    } else {
      renameSync(pendingPath, tokenPath) // ← last writer wins; every caller keeps tokenCreated = true
    }
```

When the file already exists but is empty, the process loses the link with `EEXIST`, reads nothing back, and falls into a plain truncate-then-write at `apiToken.ts:64`:

```ts
  const winner = readPublishedToken(tokenPath)
  if (!tokenCreated && !winner) {
    writeFileSync(tokenPath, `${token}\n`, { mode: 0o600 }) // ← no exclusivity; also briefly empties the file for others
    tokenCreated = true
  }
```

A 12-process probe on a copy of this function showed the problem on both paths:
- **Pre-existing empty file:** 13 of 30 rounds ended with more than one token.
- **`linkSync` forced to throw `EPERM`** (standing in for FAT/exFAT and some network or FUSE mounts): all 30 rounds diverged, and 330 of 360 processes held a token the file did not contain.

The damage shows up at `packages/ui/vite.config.ts:100`, which re-reads the file to inject `window.VITEST_API_TOKEN`. Several processes also get `tokenCreated=true`, so each one opens an authenticated URL.

> 🔧 **Fix:** every publishing path refuses the second writer, including after an empty or truncated file and on filesystems without hard links, so that processes racing on any starting state return the token the file holds; the normal link path keeps working as it does now.

---

### 🟡 2 · A read error is taken to mean "no token", so a valid token gets overwritten

`packages/vitest/src/node/config/apiToken.ts:29` · A token file that exists but can't be read (`EACCES`, or a transient `EMFILE`/`EBUSY`) is replaced with a new token, which logs out every tab and process using the old one.

`readPublishedToken` at `apiToken.ts:29` swallows every error, not only "file not found":

```ts
function readPublishedToken(tokenPath: string): string | undefined {
  try {
    return readFileSync(tokenPath, 'utf-8').trim() || undefined
  } catch {
    return undefined // ← EACCES / EMFILE / EBUSY look the same as ENOENT
  }
}
```

In that case the link fails with `EEXIST`, the second read also returns `undefined`, and line 66 overwrites the existing file. Before this change, `existsSync` was true, `readFileSync` threw, and `resolveApiToken` moved on to the next path without touching the file.

> 🔧 **Fix:** only "file not found" or an empty file counts as "no token"; any other read failure goes up to `resolveApiToken`'s fallback the way it did before, and an empty file is still regenerated.

---

### 🟡 3 · The race this PR fixes has no test

`packages/vitest/src/node/config/apiToken.ts` changes, but every test in `test/unit/test/api-token.test.ts` is a single call in a single process. These cases are not reached:

| Case | Input | Expected |
|---|---|---|
| The process loses the link to an existing token | `tokenPath` appears with `winner\n` between the first read and `linkSync` | returns `{ token: 'winner', tokenCreated: false }`, and the file still holds `winner` |
| Empty file gets regenerated | file holding `''` | the returned token equals the file's trimmed contents, `tokenCreated` is `true`, and the directory holds only `API_TOKEN_FILE` |
| Link not supported | `linkSync` throws `{ code: 'EPERM' }` | the file holds the returned token and no pending file is left |
| Several processes start at once | N child processes on one fresh `tokenPath` | all return the same non-empty token, it equals the file, and exactly one has `tokenCreated: true` |
| Permissions | a fresh path (not Windows) | the file mode is `0o600` and the directory mode is `0o700` |

> 🔧 **Fix:** each row has a test that fails with the change reverted; the five existing cases stay as they are.

---

The `vitest` test suite was not run because the checkout has no `node_modules`. The multi-process results above come from standalone Node probes that copy the changed function. Nothing was posted to GitHub.
