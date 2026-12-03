## 🟢 Ship it.

Nothing here needs to change before merge. The short-name check stays at the same Windows-only guard in `ServeHTTP`. It now looks at every path component, and both the narrower rule and the parent-directory bypass are pinned by tests.

What this change does, verified:

- [x] The old check was `len(path.Base(trimmedPath)) <= 12 && strings.Contains(trimmedPath, "~")`, which only measured the last component. It is replaced by `hasWindowsShortName(r.URL.Path)`, which splits on both `/` and `\` and trims trailing dots and spaces from each component (`modules/caddyhttp/fileserver/staticfiles.go:287`). A request like `/PROTEC~1/this-is-a-long-final-filename.txt` can no longer slip past the hide rules through a short-name parent directory.
- [x] The rule lives in one place. Nothing else in `modules/caddyhttp` detects short names, and the new check sits next to the existing ADS rejection under the same `runtime.GOOS == "windows"` guard, so it follows the existing pattern.
- [x] The narrower syntax (base of 8 characters or fewer, extension of 3 or fewer, the 8.3 character set, a numeric suffix after the last `~`) is a deliberate choice stated in the PR description. Names like `my f~1.txt` and `café~1.txt` now reach the filesystem instead of getting a 400.
- [x] Both directions are covered. `TestHasWindowsShortName` passes on head (`go test ./modules/caddyhttp/fileserver -run TestHasWindowsShortName`). The Windows-only regression test compiles (`GOOS=windows go test -c`) and checks two things: the short-name parent path returns a 400 `HandlerError`, and the four ordinary tilde names are served with a 200 and the right body.

I couldn't run the Windows test on this machine, only compile it. Reading the old code, a reverted check would let the parent-path request through to a 404 and reject `my f~1.txt` with a 400, so both of its assertions should fail with the change reverted.

Out of scope, but look at this: the `file` matcher (`matcher.go`, used by `try_files`) runs no ADS or short-name check of its own. Whether a file exists there can still be probed through an 8.3 alias. This was already the case before this change.
