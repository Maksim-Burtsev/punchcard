## 🟡 Right shape, notes #1.

The change is fine to merge. Before merging, consider giving the token file a single exclusive publish path. Right now only the main path is protected against a second writer; the two fallback paths still overwrite whatever is there.

### 🟡 1 · Two fallback paths can still overwrite the token that the link step protects

`packages/vitest/src/node/config/apiToken.ts:58` · *Principle:* **Make the store refuse the second concurrent writer** — Martin Kleppmann & Chris Riccomini (*Designing Data-Intensive Applications*), Dan Bergh Johnsson, Daniel Deogun & Daniel Sawano (*Secure by Design*).

The PR's guarantee is that "every process agrees on one token". `linkSync` makes that true on the main path, but the function has two other ways to write the file, and neither stops a second writer. So the issue's symptom can still happen on the paths this PR was meant to cover. The worst case is a process whose token doesn't match the file, which leaves the run stuck on the 60s connection timeout. That is wrong data, not just repeated work, so the "harmless race" exception doesn't apply.

The publish block in `packages/vitest/src/node/config/apiToken.ts:50-68`:

```ts
  let tokenCreated = true
  try {
    // linking fails when another process already published, which keeps a single winner
    linkSync(pendingPath, tokenPath)
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'EEXIST') {
      tokenCreated = false
    } else {
      renameSync(pendingPath, tokenPath)          // ← overwrites: the race the description rejects for rename
    }
  } finally {
    rmSync(pendingPath, { force: true })
  }

  const winner = readPublishedToken(tokenPath)
  if (!tokenCreated && !winner) {
    writeFileSync(tokenPath, `${token}\n`, { mode: 0o600 })   // ← plain write: the original non-atomic race
    tokenCreated = true
  }
```

The description itself says `renameSync` "clobbers" and leaves the losing process holding "a token the file no longer holds". Yet that is exactly the fallback on line 58 when the link fails for any reason other than `EEXIST`.

The repair branch on lines 65–67 runs when the file exists but is empty or whitespace-only. That happens with a leftover truncated file, or while an older Vitest, which still uses a plain `writeFileSync`, is partway through creating it. In that case every process that sees the empty file writes its own UUID, and the last one wins. That is the same mismatch, reached through the new code.

The repo already uses a "fail if the file exists" write elsewhere, in `packages/vitest/src/node/coverage.ts:1011-1015`:

```ts
      // `wx` fails with EEXIST if the file already exists, so only one process wins.
      await fs.writeFile(this.lockFile, payload, { flag: 'wx' })
      return true
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code === 'EEXIST') {
```

> 🧭 **Alternative:** Use one publish step that refuses a second writer and send every path through it.
> - **Empty or truncated file:** `rmSync` it, then retry the `linkSync` step a bounded number of times. Don't write in place.
> - **Link not supported** (for any error other than `EEXIST`): fall back to an exclusive create with `{ flag: 'wx' }`, as `coverage.ts:1012` does, instead of `renameSync`.
>
> Keep the "loser adopts the stored token" read-back. The unique pending-file name and the cleanup in `finally` stay as they are.

---

What I checked and found no problem with:
- **Layer:** the fix sits in the module that owns the token file. All consumers go through `resolveApiToken`: `config/resolveConfig.ts:1180` and `packages/ui/vite.config.ts:100`. Neither had to change.
- **New helpers:** `readPublishedToken` has two internal call sites. `resolveTokenFromPath` is exported only so the tests can reach it, and it adds no new abstraction layer.
- **Duplication:** the existing `atomicWriteFile` in `cache/fsModuleCache.ts:393` writes to a temp file and renames over the target, which overwrites any existing file. That is the opposite of what this PR needs, so writing a separate publish routine is justified rather than duplicated code.
- **Change shape:** one commit with only the behavior change, its tests, and no mixed-in restructuring. The file's history shows no pile of earlier fixes.