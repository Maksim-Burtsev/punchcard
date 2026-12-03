## 🟡 Ship with care.

Nothing blocks the merge. The one question is about the narrowed check: before this change a non-ASCII tilde name was rejected, and now it is served. Please confirm that is safe on volumes that allow extended characters in short names. If it is not, close it in this PR.

### 🔵 1 · Non-ASCII short-name aliases now pass the check

`modules/caddyhttp/fileserver/staticfiles.go:271` · On a Windows volume whose short names can contain non-ASCII characters, a request using that alias is no longer rejected, so it can get around `hide`.

The base version rejected any tilde path whose last component was 12 bytes or shorter. That was a broad check that failed closed, at `modules/caddyhttp/fileserver/staticfiles.go:278` in the base tree:

```go
trimmedPath := strings.TrimRight(r.URL.Path, ". ") // Windows ignores trailing dots and spaces, sigh
if len(path.Base(trimmedPath)) <= 12 && strings.Contains(trimmedPath, "~") {
```

The diff replaces it with an exact grammar that accepts only ASCII letters, digits and listed punctuation in each part. Any character outside that set makes the component "not a short name", and the request is let through:

```go
func validWindowsShortNamePart(s string) bool {
	for _, c := range s {
		if (c >= 'a' && c <= 'z') ||
			(c >= 'A' && c <= 'Z') ||
			(c >= '0' && c <= '9') ||
			strings.ContainsRune(windowsShortNamePunctuation, c) {
			continue
		}
		return false // ← any non-ASCII rune: not treated as an alias, request proceeds
	}
	return true
}
```

The new test pins this loosening as intended, at `modules/caddyhttp/fileserver/staticfiles_test.go:200`. The base version rejected `/café~1.txt` (11 bytes, contains `~`), and this PR serves it:

```go
			name: "non-ASCII short name shape",
			path: "/café~1.txt",
			want: false,
```

From here on, `hide` is only as safe as this grammar is faithful to what the filesystem accepts as an alias. Any difference now fails open, where before it failed closed. NTFS can be set to keep extended characters in 8.3 names (the `NtfsAllowExtendedCharacterIn8dot3Name` setting), and I could not rule out FAT volumes doing the same. I could not run this on Windows, so the bypass is reasoned from the code, not demonstrated.

> 🔧 **Fix:** either extend the alias grammar to cover characters an 8.3 name can legally hold on every volume type Caddy may serve from, or keep failing closed for non-ASCII tilde components. Ordinary ASCII long names with a tilde must stay servable either way.

---

I verified:
- `TestHasWindowsShortName` passes in the PR tree.
- `GOOS=windows go vet` compiles the new Windows-only test cleanly.
- If the change is reverted, both new tests go red: the helper test no longer compiles, and the Windows test's `/PROTEC~1/...` request gets 404 instead of 400 (reasoned from the code, not run).

The repository was not modified; the temporary worktrees I used have been removed.
