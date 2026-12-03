## 🟠 Ship after #1.

Finding #1 must be fixed before merge: the stricter check now lets through short names with non-ASCII characters, which the old check blocked. #2 lists missing tests and can be closed in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Short names with non-ASCII characters now get past the guard | `modules/caddyhttp/fileserver/staticfiles.go:271` |
| 2 | 🟡 DESIGN | The new short-name guard has untested cases | `modules/caddyhttp/fileserver/staticfiles.go` |

---

### 🔴 1 · Short names with non-ASCII characters now get past the guard

`modules/caddyhttp/fileserver/staticfiles.go:271` · On Windows, a hidden file whose short name contains non-ASCII characters can now be requested by that short name. The old guard returned 400 for those paths.

The new character check at `modules/caddyhttp/fileserver/staticfiles.go:271` only accepts ASCII letters, digits and a punctuation list:

```go
func validWindowsShortNamePart(s string) bool {
	for _, c := range s {
		if (c >= 'a' && c <= 'z') ||
			(c >= 'A' && c <= 'Z') ||
			(c >= '0' && c <= '9') ||
			strings.ContainsRune(windowsShortNamePunctuation, c) {
			continue
		}
		return false // ← 'É', '新' → component is treated as "not a short name"
	}
	return true
}
```

`hasWindowsShortName` at `modules/caddyhttp/fileserver/staticfiles.go:293` skips any component that fails this check. It also measures the 8-character limit in UTF-8 bytes, but Windows counts an 8.3 name in code-page bytes:

```go
		if len(base) > 8 || !validWindowsShortNamePart(base) ||
			(hasExtension && (len(extension) > 3 || !validWindowsShortNamePart(extension))) {
			continue
		}
```

I ran the old guard and the new one side by side on two such paths:

```text
"/CAFÉ~1.TXT"            main=true this-PR=false
"/新しい~1/index.html"      main=true this-PR=false
```

Real 8.3 short names can include characters from the system's code page above ASCII. Japanese Windows, for example, shows names like `新しい~1`, and FAT volumes keep such characters. I could not confirm on a Windows machine that NTFS resolves these particular paths. The test suite also fixes the gap in place: `staticfiles_test.go:200` asserts `/café~1.txt` → `false`.

Once the guard lets a path through, it goes straight to `SanitizedPathJoin` and the OS open. The hide list only compares long-name strings, so this guard is the only thing that stops access by short name.

> 🔧 **Fix:** Any path component Windows could treat as a short name must be rejected, including names with non-ASCII code-page characters (count length by characters, not UTF-8 bytes). Ordinary ASCII names with a tilde that are not short names, such as `ordinary~name`, `my file~1.txt` and `MY+F~1.TXT`, must still be served.

---

### 🟡 2 · The new short-name guard has untested cases

`modules/caddyhttp/fileserver/staticfiles.go` changes, and no test covers these cases:

| Case | Input | Expected |
|---|---|---|
| lowercase short name in a parent folder | `hasWindowsShortName("/protec~1/this-is-a-long-final-filename.txt")` | `true`; Windows matches names case-insensitively |
| trailing dot or space on a parent folder above a long filename | `"/PROTEC~1./this-is-a-long-final-filename.txt"`, `"/PROTEC~1 /this-is-a-long-final-filename.txt"` | `true`; the current trailing-dot and middle-component cases also pass with the change reverted, so they prove nothing |
| a real short name end to end on Windows | create `secret-directory-name/file.txt`, list it in `Hide`, get its short name with `GetShortPathName` (skip the test if the volume doesn't generate short names), request `/<SHORT>/file.txt` | `HandlerError` with status 400 and the `illegal short name` error, not just any 400 |

> 🔧 **Fix:** Each row has a test that fails when the change is reverted, and the existing tests for ordinary tilde names still pass.

Out of scope, but worth a look: on Windows, the `file` matcher and `try_files` (`matcher.go`) check whether files exist with no short-name or ADS guard. A config like `@x file {path}` can therefore reveal whether a hidden file exists by its short name. That gap was there before this change.
