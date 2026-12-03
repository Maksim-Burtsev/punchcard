6 findings, most severe first:

1. `packages/vitest/src/node/config/apiToken.ts:58`: On filesystems that don't support hard links, every process overwrites the token, so the "single winner" guarantee is lost. When `linkSync` fails with anything other than EEXIST (EPERM, ENOTSUP, EXDEV, ENOSYS on FAT/exFAT, some network mounts or container volumes), the code falls back to `renameSync`, which replaces any token already published. Fix: in the fallback, publish with `writeFileSync(tokenPath, ..., { flag: 'wx' })`, or `openSync` with 'wx', and treat EEXIST as a loss, then re-read the file. Don't use an unconditional rename.

   Failure scenario: Two Vitest processes start on an exFAT or SMB data dir. Both get EPERM from link. Process A renames its token into place and returns tokenA. Process B then renames over it and returns tokenB. Both report tokenCreated=true. Process A's server now checks against tokenA, but the file holds tokenB, so browser/UI clients that read the file get rejected by A.

2. `packages/vitest/src/node/config/apiToken.ts:66`: The recovery path for an empty or unreadable token file writes it non-atomically, so the race this change meant to fix can still happen. When link fails with EEXIST and the file reads as empty, `writeFileSync` truncates the file and then writes it. A concurrent reader can see the empty file in between, decide it also has to recover, and overwrite the token. Fix: publish the replacement atomically too, for example write a pending file and `renameSync` it over the empty file. Then re-read the file and return what it actually contains.

   Failure scenario: A stale zero-length `.vitest-secret-token` exists. Processes A and B both see it as empty and both get EEXIST from link. A truncates and writes tokenA. B reads in the truncated window, sees nothing, and writes tokenB. Both return tokenCreated=true with different tokens, and the file matches only B.

3. `packages/vitest/src/node/config/apiToken.ts:74`: When tokenCreated is true, the function returns its own in-memory `token` even though it has just re-read the file into `winner`, and it never checks that the two match. Any later overwrite (the rename fallback or the line-66 write by another process) goes unnoticed, and the caller ends up with a token that differs from the file. Fix: return `winner` when it's defined, and set tokenCreated from `winner === token`.

   Failure scenario: Process A creates the token via rename or the line-66 write. Process B then overwrites the file before A finishes. A's `winner` read returns B's token, but A still returns its own token, so A's API server rejects clients that read the file.

4. `packages/vitest/src/node/config/apiToken.ts:48`: Pending files that contain a secret token can pile up in the token directory. The pending file is created before the try block, and it's only removed in the `finally` around `linkSync`. A crash or kill between `writeFileSync` and `rmSync` leaves `.vitest-secret-token.<pid>.<uuid>` files behind, and nothing ever cleans them up. Fix: keep the window as small as possible and remove stale `API_TOKEN_FILE.*` siblings on startup, or write the pending file to a per-process temp name that a later run cleans up.

   Failure scenario: The process gets SIGKILLed (OOM, Ctrl+C during startup) right after the pending write. Orphaned token files with valid-looking secrets build up in `~/.local/share/vitest`, or in `node_modules/.vitest` inside the repo.

5. `packages/vitest/src/node/config/apiToken.ts:31`: `readPublishedToken` swallows every read error, not just ENOENT. So when the token file exists but can't be read (EACCES, EISDIR, EMFILE), the function tries to create a new token, gets EEXIST, and then tries to overwrite a file it couldn't read. The real error is hidden and an existing token may be replaced. Fix: return undefined only for ENOENT and rethrow other errors so `resolveApiToken` falls through to the next path.

   Failure scenario: Reading the file hits a transient EMFILE (too many open files) in a large run. The function treats the file as missing, and line 66 overwrites a valid token that other running processes are still using.

6. `test/unit/test/api-token.test.ts:33`: The tests cover only single-process, sequential behavior. Nothing exercises concurrent resolution, the non-EEXIST link fallback, or whether the file matches the returned token after recovering from an empty file. The empty and whitespace-file tests only check `token !== ''`. Fix: assert `readFileSync(path).trim() === token` in the empty-file tests, and add a test that runs several resolutions concurrently (child processes) and checks they all return the same token, which is the one in the file.

   Failure scenario: Regressions in the race handling this commit is meant to fix (findings above) pass the suite unnoticed.
