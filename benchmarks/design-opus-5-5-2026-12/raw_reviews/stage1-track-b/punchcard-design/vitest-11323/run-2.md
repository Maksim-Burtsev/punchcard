## 🟡 Right shape, notes #1.

You can merge this. Before you do, consider making the hard link the only way the token file gets written, and having every process return the token it reads back from the file. Right now that only holds on the main path.

### 🟡 1 · Two fallback writes skip the single-winner rule

`packages/vitest/src/node/config/apiToken.ts:58` · *Principle:* **Make the store refuse the second concurrent writer, and keep one authoritative home for the fact** — Martin Kleppmann & Chris Riccomini (*Designing Data-Intensive Applications*), Martin Fowler (*Patterns of Enterprise Application Architecture*).

The PR makes `linkSync` the one step that refuses a second process. But the same function has two more ways to write the token file, and neither of them refuses anyone. In both cases the function returns the token it generated without reading the file back. Those are exactly the two shapes the description argues against: a write that overwrites another process's token, and a plain write that other processes can see while it is still empty.

The fallbacks, in `packages/vitest/src/node/config/apiToken.ts:53-74`:

```ts
    linkSync(pendingPath, tokenPath)
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'EEXIST') {
      tokenCreated = false
    } else {
      renameSync(pendingPath, tokenPath)          // ← overwrites; the description rejects this for that reason
    }
  } ...
  const winner = readPublishedToken(tokenPath)
  if (!tokenCreated && !winner) {
    writeFileSync(tokenPath, `${token}\n`, { mode: 0o600 })   // ← the original non-atomic write, still here
    tokenCreated = true
  }
  ...
  return { token: (tokenCreated ? token : winner) ?? token, tokenCreated }   // ← returns its own token, never re-reads the file
```

The case this PR now handles on purpose, an empty token file left on disk, goes through the plain write. If several processes hit that file at once, each one writes its own UUID and returns it. That is the same token mismatch the PR set out to fix, and the 60s hang comes back with it.

The repo already uses a single exclusive-create step that it does not bypass: `packages/vitest/src/node/coverage.ts:1012` creates its lock file with `{ flag: 'wx' }`, and on `EEXIST` it gives up instead of writing another way.

The case for the current code is real: this is cold startup code, and the fallbacks cover filesystems without hard links and files left empty by older Vitest versions. That doesn't help here, though, because the worst outcome is a wrong token, not duplicated work. That is why this is a note and not a blocker: one small function is affected and it is easy to change.

> 🧭 **Alternative:** Keep one way to write the file. Publish only with `linkSync`.
> - **Empty file already there:** `rmSync` it, then try the link again, a bounded number of times. Don't overwrite it with `writeFileSync`.
> - **Hard links unsupported:** if you keep `renameSync`, treat it as a possible loser too.
> - **Return value:** after any publish attempt, return what `readPublishedToken(tokenPath)` reads, not the token this process generated. That way every process reports the token actually stored on disk.
>
> These must keep working: the `tokenCreated` flag used at `packages/vitest/src/node/config/resolveConfig.ts:1189`, and the mode 0o600 permissions on the file.