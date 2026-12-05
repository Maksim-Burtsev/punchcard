## 🟡 Right shape, notes #1.

You can merge this. One non-blocking note: two fallback write paths go around the single-winner publish step the PR introduces.

The fix is in the right module. `packages/vitest/src/node/config/apiToken.ts` creates the token file, and its callers (`resolveConfig.ts:1180`, `packages/ui/vite.config.ts:100`, `test/ui/test/ui.spec.ts:101`) only use it through `resolveApiToken`. Rejecting empty contents at the read (`apiToken.ts:29-35`) is the right place for that check: an empty token can't be valid for any caller, so no information is lost. The repo's two existing write helpers don't fit this case. `fsModuleCache.ts:393` `atomicWriteFile` uses write-then-rename, which overwrites whatever is already there. `coverage.ts:1011` uses `{ flag: 'wx' }`, which leaves the file visible while it is still empty. Linking a fully written temp file into place is the only one of the three that is both atomic and first-writer-wins, so adding it is justified. The new `readPublishedToken` helper has two call sites. The diff is a behaviour fix plus a test, with no refactor mixed in.

---

### 🟡 1 · Two fallback write paths bypass the link-based single-winner publish

`packages/vitest/src/node/config/apiToken.ts:58` · *Principle:* **Make the store refuse the second concurrent writer** — Martin Kleppmann & Chris Riccomini (*Designing Data-Intensive Applications*), Martin Fowler (*Patterns of Enterprise Application Architecture*).

The PR's claim that "every process agrees on one token" only holds when the file is written through `linkSync`. The function has two other ways to write the token file, and neither one fails when another process has already written it. The next person to change this code has three write paths to keep in sync, and only one of them enforces the rule.

In `apiToken.ts:51-68`:

```ts
  try {
    // linking fails when another process already published, which keeps a single winner
    linkSync(pendingPath, tokenPath)              // ← path 1: exclusive
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'EEXIST') {
      tokenCreated = false
    } else {
      renameSync(pendingPath, tokenPath)          // ← path 2: overwrites the existing file
    }
  } finally {
    rmSync(pendingPath, { force: true })
  }

  const winner = readPublishedToken(tokenPath)
  if (!tokenCreated && !winner) {
    writeFileSync(tokenPath, `${token}\n`, { mode: 0o600 })   // ← path 3: in-place write
    tokenCreated = true
  }
```

Path 2 is the approach the description itself rejects: "`renameSync` would publish atomically too, but it clobbers". Path 3 is the in-place `writeFileSync` this PR replaces. The caller already handles failure here: `resolveApiToken` falls through to the next location when `resolveTokenFromPath` throws (`apiToken.ts:87-91`):

```ts
  for (const tokenPath of tokenPaths) {
    try {
      return { ...resolveTokenFromPath(tokenPath), tokenPath }
    } catch {}
  }
```

> 🧭 **Alternative:** Remove the `renameSync` fallback. Let a non-`EEXIST` link error throw so that `resolveApiToken`'s existing loop over `tokenPaths` decides what happens next. Then send the empty-existing-file recovery back through the same `linkSync` step (for example, remove the empty file and link again) instead of a third, in-place `writeFileSync`. That leaves one exclusive write path for the file. A non-empty file must still be read and reused as-is (`apiToken.ts:38-41`), and `tokenCreated` must stay true only for the process that actually wrote the token, because `resolveConfig.ts:1189` uses it to decide which UI URL to open.