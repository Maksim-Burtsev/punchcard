## 🟡 Ship with care.

Nothing here blocks the merge. One question should be answered before the merge, or as a follow-up: the new rule only rejects a path segment if every character is plain ASCII. A real short name that contains other characters would get past it.

---

### 🔵 1 · The short-name check now lets through any alias with non-ASCII characters

`modules/caddyhttp/fileserver/staticfiles.go:269` · On a volume whose short names keep accented letters, a request using such a short name would skip the 400 and could get around `hide`.

The old check was strict. If the last path segment was 12 characters or shorter and the path held a `~` anywhere, it rejected the request. The second commit replaces this with a list of allowed characters, defined at `modules/caddyhttp/fileserver/staticfiles.go:269`:

```go
const windowsShortNamePunctuation = "$%'-_@~`!(){}^#&"

func validWindowsShortNamePart(s string) bool {
	for _, c := range s {
		if (c >= 'a' && c <= 'z') ||
			(c >= 'A' && c <= 'Z') ||
			(c >= '0' && c <= '9') ||
			strings.ContainsRune(windowsShortNamePunctuation, c) {
			continue
		}
		return false   // ← any other rune: segment is treated as a long name and served
	}
	return true
}
```

The unit test at `modules/caddyhttp/fileserver/staticfiles_test.go:200` locks in that a non-ASCII segment shaped like a short name is allowed, and the Windows test serves `café~1.txt`:

```go
			name: "non-ASCII short name shape",
			path: "/café~1.txt",
			want: false,
```

So the guard no longer fails closed. It is now only as safe as its copy of the Windows short-name rules is complete. Windows can produce short names with extended code-page characters in two cases: when `NtfsAllowExtendedCharacterIn8dot3Name` is turned on, and possibly on FAT volumes. If it does, a request like `/CAFÉBA~1/secret.txt` passes this check, while `hide` only compares the long name. I couldn't confirm the actual Windows behaviour from here, which is why this is a question and not a blocker. The PR description deliberately keeps ordinary tilde names working, but it doesn't mention these extended-character short names.

> 🔧 **Fix:** Decide which way the guard fails. Either reject a short-name-shaped segment whatever its characters are, or document that only ASCII short names are covered and why that is enough. Ordinary long tilde names like `ordinary~name-with-long-suffix.txt` must still be served either way.

---

Out of scope, but worth a look: the `file` / `try_files` matcher at `modules/caddyhttp/fileserver/matcher.go:471` stats candidate paths without either Windows guard. It can't serve the file, but its match or no-match result still shows whether a short-name path exists.

Note on how this ran: I took the shortcut path with no subagents and created no scratch worktrees. I ran just one test, `go test ./modules/caddyhttp/fileserver -run TestHasWindowsShortName`, directly in your repository, and it passed. Its only output went to the Go build cache. I could not run the Windows-only test.
