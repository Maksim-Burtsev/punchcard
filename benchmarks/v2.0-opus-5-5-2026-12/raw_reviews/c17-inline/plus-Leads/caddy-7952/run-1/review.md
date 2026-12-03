## 🟠 Ship after #1.

Finding #1 must be fixed before merge. The parent-component coverage works, but the new check accepts a short-name shape that the old check rejected.

### 🔴 1 · The guard now lets through short names that contain non-ASCII characters, which the old check refused

`modules/caddyhttp/fileserver/staticfiles.go:269` · On Windows, a request that uses a file's 8.3 alias can now get past the guard if the alias contains a non-ASCII character (an accented letter, for example). Hiding hidden files is exactly what this guard is there to protect.

The new predicate treats a component as a short name only if every character is in an ASCII allowlist, at `modules/caddyhttp/fileserver/staticfiles.go:269`:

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
		return false
	}
	return true
```

Any component outside that allowlist is skipped as "not a short name", at `modules/caddyhttp/fileserver/staticfiles.go:293`:

```go
		if len(base) > 8 || !validWindowsShortNamePart(base) ||
			(hasExtension && (len(extension) > 3 || !validWindowsShortNamePart(extension))) {
			continue // ← a component the allowlist doesn't cover is treated as safe
		}
```

I ran the old expression and the new predicate side by side on macOS against the head tree:

```
"/CAFÉ~1.TXT"          main=true  thisPR=false
"/RÉSUMÉ~1/secret.txt" main=true  thisPR=false
"/café~1.txt"          main=true  thisPR=false
```

The DOS 8.3 character set includes the extended OEM code-page characters. As I understand NTFS's documented generation rule, it keeps characters that map to the OEM code page and replaces only the ones that don't map with `_`. So a hidden `café-secrets.txt` would get an alias like `CAFÉ-S~1.TXT`, and that alias passes the new predicate. I didn't execute that Windows-side behavior here, because there's no NTFS volume available. The new test at `modules/caddyhttp/fileserver/staticfiles_test.go:200` locks in "non-ASCII short name shape → false". That decision protects a real long name, but the PR doesn't mention that it also opens this alias path.

The broader problem is the guard's failure mode. The old check over-approximated: a misjudged name got a spurious 400. The new check tries to copy NTFS's exact grammar, so every place where it diverges from Windows becomes a bypass. The PR doesn't say that the guard now fails open on those gaps.

> 🔧 **Fix:** Refuse every path component that Windows could resolve as an 8.3 alias, including ones with non-ASCII characters, and keep a false 400 as the failure mode rather than a pass-through. Include a test for an accented short-name alias in both the final and a parent position. The ordinary long tilde names in the Windows test must keep returning 200.

Out of scope, but worth checking: the `file` matcher (`fileserver/matcher.go`) resolves candidates on Windows without any short-name check of its own. It relies on `file_server` to reject them later.
