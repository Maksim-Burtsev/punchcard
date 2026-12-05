## 🟡 Right shape, notes #1.

The fix belongs in this file and can merge. Before merging, consider collapsing the three ways the token file gets published into the single exclusive-create path that the description argues for.

- **Right layer:** the fault (create the file first, write it second, and read it in between) is fixed in `packages/vitest/src/node/config/apiToken.ts`. That module owns the token file. Its callers, `resolveConfig.ts:1180` and `packages/ui/vite.config.ts:100`, keep their interface unchanged. Nothing downstream has to work around an empty token.
- **Choice between the existing repo patterns is argued:** the repo already has a temp-file-then-rename helper (`node/cache/fsModuleCache.ts:393` `atomicWriteFile`) and a create-only-if-missing (`wx`) lock (`node/coverage.ts:1012`). The description explains why rename's overwrite-whatever-is-there behaviour is wrong when the first process must win. The helper is also async and private to its module, so not reusing it is a stated choice, not drift.
- **The new helper earns its place:** `readPublishedToken` is used at both read sites (`apiToken.ts:38`, `:64`). It is the one place that decides an empty file means "no token" — no extra layer.
- **No new mutable state:** the file on disk stays the single source of the token.

---

### 🟡 1 · The publish step has three ways to write the token file, and two of them overwrite it

`packages/vitest/src/node/config/apiToken.ts:58` · *Principle:* **Leave exactly one door to state an invariant depends on** — Martin Fowler (*Refactoring*), Eric Evans (*Domain-Driven Design*).

The description's design rests on one rule: exactly one process publishes the token, and every other process adopts what is in the file. The function now writes the file in three ways: `linkSync`, which fails if the file already exists; `renameSync`, which overwrites; and a plain `writeFileSync`, which also overwrites. The description itself rejects overwriting. Whoever next edits this function has to work out which branch keeps the rule.

The cleanup of a leftover empty or partial file has no explicit step either. It happens only because such a file makes `linkSync` fail with `EEXIST`. The code then reads an empty token at `:64` and falls into the plain-write branch, which is the non-atomic write this PR set out to remove. The function runs once per startup and the change stays inside it, so this is a note, not a blocker.

In `apiToken.ts:51-68`:

```ts
  try {
    // linking fails when another process already published, which keeps a single winner
    linkSync(pendingPath, tokenPath)              // ← way 1: create only if missing
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'EEXIST') {
      tokenCreated = false
    } else {
      renameSync(pendingPath, tokenPath)          // ← way 2: overwrites
    }
  } finally {
    rmSync(pendingPath, { force: true })
  }

  const winner = readPublishedToken(tokenPath)
  if (!tokenCreated && !winner) {
    writeFileSync(tokenPath, `${token}\n`, { mode: 0o600 })   // ← way 3: plain write, overwrites
    tokenCreated = true
  }
```

> 🧭 **Alternative:** Make `linkSync` the only way the token gets published.
> - **Leftover empty or partial file:** when the first read at `:38` finds the file but gets no token, delete it with `rmSync(tokenPath, { force: true })`, then go through the same `linkSync`. Recovering a bad file becomes an explicit step instead of a side effect of losing the race.
> - **`linkSync` fails with anything other than `EEXIST`:** throw. `resolveApiToken` (`apiToken.ts:87-91`) already catches errors and moves on to the next token location. If a fallback for filesystems without hard links really is needed, keep the `renameSync` and add a one-line comment saying it is the deliberate overwriting exception.
> - **What must keep working:** an empty or whitespace-only file still gets a new token, no pending files are left behind, and the token returned always matches the one stored in the file.