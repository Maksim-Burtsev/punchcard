## 🟡 Ship with care.

Nothing here blocks the merge. Before merging, the author should confirm that #1 is a deliberate choice: the new rule lets non-ASCII 8.3 aliases through, and the old check rejected some of them. #2 is a test gap and can be fixed in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔵 QUESTION | The new short-name rule only accepts ASCII, so a non-ASCII 8.3 alias now gets past the guard | `modules/caddyhttp/fileserver/staticfiles.go:271` |
| 2 | 🟡 DESIGN | The tests don't cover lowercase short-name lookups | `modules/caddyhttp/fileserver/staticfiles_test.go` |

---

### 🔵 1 · The new short-name rule only accepts ASCII, so a non-ASCII 8.3 alias now gets past the guard

`modules/caddyhttp/fileserver/staticfiles.go:271` · A Windows server whose volume stores non-ASCII short names can serve a hidden file through its alias, for example `CAFÉ~1.TXT`, even though the old check refused that request.

The diff only lets ASCII letters, digits and a fixed punctuation set into a short-name component, in `validWindowsShortNamePart`:

```go
func validWindowsShortNamePart(s string) bool {
	for _, c := range s {
		if (c >= 'a' && c <= 'z') ||
			(c >= 'A' && c <= 'Z') ||
			(c >= '0' && c <= '9') ||
			strings.ContainsRune(windowsShortNamePunctuation, c) {
```

The new test treats this as intended behavior, at `modules/caddyhttp/fileserver/staticfiles_test.go:200`:

```go
			name: "non-ASCII short name shape",
			path: "/café~1.txt",
			want: false,
```

The old check rejected any path containing a `~` whose last component was at most 12 bytes long, so `/café~1.txt` (11 bytes) got a 400. Now it reaches the filesystem. Windows can store short names with OEM extended characters: FAT volumes do, and so does NTFS after `fsutil behavior set allowextchar 1`. On those systems a request for the alias of a hidden long name gets past this guard. I couldn't run this on Windows. I did run the new helper on `/CAFÉ-S~1.TXT` and `/RÉSUMÉ~1.DOC`, and it returned `false` for both. The old byte-length check also let those two through (14 bytes each), so part of this gap was already there. The question is whether this PR should close the non-ASCII case or keep the posture of rejecting anything uncertain.

> 🔧 **Fix:** Any component that can resolve to an 8.3 alias on a supported Windows volume, non-ASCII ones included, should be rejected. Long names with a `~` in them, like `ordinary~name-with-long-suffix.txt`, should still be served.

---

### 🟡 2 · The tests don't cover lowercase short-name lookups

The change is in `modules/caddyhttp/fileserver/staticfiles.go`. Every positive case in `TestHasWindowsShortName` uses an uppercase alias or punctuation only. Windows looks names up case-insensitively, and this case has no test:

| Case | Input | Expected |
|---|---|---|
| lowercase alias in a parent component | `hasWindowsShortName("/protec~1/file.txt")` | `true` (the helper returns `true` today; nothing pins it) |

> 🔧 **Fix:** Add a test that fails if the character check ever stops accepting lowercase letters. The current uppercase and punctuation cases must keep passing.

---

Out of scope, but worth a look: the `file` matcher (`try_files`) in `modules/caddyhttp/fileserver/matcher.go` builds Windows paths with no ADS or short-name check, so it can still reveal whether a file exists through its alias.
