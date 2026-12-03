## 🟠 Ship after #1.

The change fixes the parent-component bypass, but it also narrows the old filter: paths with non-ASCII short names were rejected before this change and now get through. Close that gap before merge.

### 🔴 1 · The ASCII-only short-name rule lets non-ASCII short names past a filter that used to block them

`modules/caddyhttp/fileserver/staticfiles.go:271` · On Windows, an operator who hides a file or directory with an accented name can have it served again through that name's 8.3 alias.

The new check counts a component as a short name only if every character is ASCII or one of the listed punctuation marks. The helper is `validWindowsShortNamePart` at `modules/caddyhttp/fileserver/staticfiles.go:271`:

```go
func validWindowsShortNamePart(s string) bool {
	for _, c := range s {
		if (c >= 'a' && c <= 'z') ||
			(c >= 'A' && c <= 'Z') ||
			(c >= '0' && c <= '9') ||
			strings.ContainsRune(windowsShortNamePunctuation, c) {
			continue
		}
		return false   // ← any non-ASCII letter means "not a short name"
	}
```

A component that fails this test is skipped as an ordinary name. The skip is in `hasWindowsShortName` at `modules/caddyhttp/fileserver/staticfiles.go:292`:

```go
		base, extension, hasExtension := strings.Cut(component, ".")
		if len(base) > 8 || !validWindowsShortNamePart(base) ||
			(hasExtension && (len(extension) > 3 || !validWindowsShortNamePart(extension))) {
			continue   // ← CAFÉSE~1 is never examined
		}
```

Windows builds short names from the system's OEM code page, not just from ASCII. So a directory named `cafésecret` can get a short name like `CAFÉSE~1`, and a request for that alias resolves to the hidden directory. `fileHidden` then compares the request against the long name, so it doesn't match. I ran the old expression and the new function on the same inputs in a test file:

```
"/CAFÉSE~1/secret.txt"                        old=true new=false
"/cafése~1/secret.txt"                        old=true new=false
"/NAÏVE~1/x.txt"                              old=true new=false
"/PROTEC~1/this-is-a-long-final-filename.txt" old=false new=true
```

Rejecting a short name only when we're sure is the risky direction for a hide-bypass guard. The test case `non-ASCII short name shape` (`staticfiles_test.go:200`, `"/café~1.txt"` → `false`) locks in that direction. I couldn't run this on Windows here. Running `dir /x` on an NTFS volume with a non-ASCII directory name will confirm which short name Windows actually generates.

> 🔧 **Fix:** Reject any component Windows could resolve as a short name, including ones made of non-ASCII OEM-code-page characters. Treat an uncertain component as a short name rather than an ordinary one. Long tilde names that can't be 8.3 aliases (`ordinary~name-with-long-suffix.txt`) should still be served, and the `café~1` test case should assert rejection.

---

Out of scope, but look at this: the `file` matcher in `fileserver/matcher.go` has no ADS or short-name guard of its own. It relies on `file_server` running on the rewritten path afterward. Configs that use `try_files` without `file_server` get no protection from either check.
