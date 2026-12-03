## 🟠 Ship after #1.

Fix #1 before merge. If a token file is already empty when processes start together, they still end up with different tokens, which is the bug this PR is meant to close. #2 and #3 can follow later.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | An empty token file brings the two-tokens race back through a plain overwrite | `packages/vitest/src/node/config/apiToken.ts:64` |
| 2 | 🟡 DESIGN | The `renameSync` fallback clobbers, which the description says it rules out | `packages/vitest/src/node/config/apiToken.ts:53` |
| 3 | 🟡 DESIGN | The race-resolution branches have no test that pins them | `packages/vitest/src/node/config/apiToken.ts` |

---

### 🔴 1 · An empty token file brings the two-tokens race back through a plain overwrite

`packages/vitest/src/node/config/apiToken.ts:64` · When several vitest processes start against an existing empty or whitespace-only token file, each one writes and returns its own token. Only the last writer matches the file on disk, so the others' browser clients hit the same 60s websocket hang.

An empty file counts as "no token", so every process reaches the link step. The link fails with `EEXIST` for all of them because the empty file exists. They then reach the new fallback in `resolveTokenFromPath`:

```ts
  const winner = readPublishedToken(tokenPath)
  if (!tokenCreated && !winner) {
    writeFileSync(tokenPath, `${token}\n`, { mode: 0o600 })   // ← truncate-and-write, nothing refuses the second writer
    tokenCreated = true                                         // ← every racer now claims to be the creator
  }
```

Each process returns its own token at line 74, whatever the file now holds:

```ts
  return { token: (tokenCreated ? token : winner) ?? token, tokenCreated }
```

A copy of this function was run with 8 processes against a pre-created empty file and no injected delay. 11 of 20 rounds diverged, for example `distinct=4 tokenCreated=4 mismatchWithDisk=3`. An absent file gave 0 divergent rounds out of 20.

An empty file left on disk is the state the base code's non-atomic write leaves after a crash mid-write. The new zero-length and whitespace tests target that state, but only with one process. Every racer also gets `tokenCreated: true`, so `resolveConfig.ts:1189` opens several `?token=` tabs, and their cookies overwrite each other.

> 🔧 **Fix:** Replacing an empty or unreadable token file must go through a publish step that refuses a second writer, so all concurrent processes return the token the file finally holds. A lone process that finds an empty file must still regenerate it and report `tokenCreated: true`.

---

### 🟡 2 · The `renameSync` fallback clobbers, which the description says it rules out

`packages/vitest/src/node/config/apiToken.ts:53` · On a filesystem where hard links fail with something other than `EEXIST` (`EPERM`/`ENOTSUP`, e.g. FAT/exFAT and some network or FUSE mounts), every concurrent process overwrites the file and keeps its own token.

The publish step in `resolveTokenFromPath`:

```ts
    linkSync(pendingPath, tokenPath)
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'EEXIST') {
      tokenCreated = false
    } else {
      renameSync(pendingPath, tokenPath)   // ← unconditional replace; tokenCreated stays true, winner never consulted
    }
```

The PR description rejects `renameSync` for exactly this reason: "it clobbers, and then the process that lost the race keeps a token the file no longer holds". With `linkSync` forced to throw `EPERM`, an 8-process race diverged in 10 of 10 rounds (`distinct=8 tokenCreated=8 mismatchWithDisk=7`). With a delay injected, the rename also overwrote a token another process had already published.

> 🔧 **Fix:** When hard links are unavailable, publishing must still refuse to replace a token that is already there, or the loser must adopt what the file holds. A single process creating a token on such a filesystem must still succeed.

---

### 🟡 3 · The race-resolution branches have no test that pins them

`packages/vitest/src/node/config/apiToken.ts` changes, and the only cases a revert of the production change would turn red are the empty-file and whitespace-file inputs, which only check that the token isn't `''`. Mutants were run against a standalone copy of the five assertions (the suite itself can't run here: there's no `node_modules`). A loser that keeps its own token, a loser that claims `tokenCreated: true`, a plain non-atomic write in place of `linkSync`, and a temp file written with mode 0644 and never chmod'ed each passed all five.

| Case | Input | Expected |
|---|---|---|
| `EEXIST` loser adopts the winner | `linkSync` hits a file another process published (mocked, or a pre-created file with the first read stubbed) | the result is `{ token: <file contents>, tokenCreated: false }`, and the file is unchanged |
| a fresh creation reports itself | an absent path | `tokenCreated: true`, and the file equals the returned token |
| the non-`EEXIST` link fallback | `linkSync` throws `EPERM` | the file equals the returned token, and only the token file remains in the directory |
| file permissions | an absent path | the file mode is `0o600` and the directory mode is `0o700` |
| concurrent agreement | N child processes resolving the same absent path at once | one distinct token, exactly one `tokenCreated: true`, and that token matches the file |

> 🔧 **Fix:** Each row needs a test that goes red when that branch's behaviour is reverted. The five existing tests must keep passing.
