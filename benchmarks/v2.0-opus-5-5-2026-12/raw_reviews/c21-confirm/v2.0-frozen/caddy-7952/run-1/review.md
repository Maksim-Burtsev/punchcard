## 🟡 Ship with care.

Nothing here blocks the merge. The new guard closes the parent-component bypass it was written for. One question: the PR deliberately stops rejecting short-name-shaped components that contain non-ASCII characters, which the old guard did reject, and that choice should be confirmed before merge.

### 🔵 1 · Non-ASCII short-name components now get past the guard the old check enforced

`modules/caddyhttp/fileserver/staticfiles.go:271` · On a Windows volume where short names can contain extended characters, a request that uses that kind of alias no longer gets a 400. Blocking these aliases was the guard's only job, so it could get around `hide`.

The new grammar check at `modules/caddyhttp/fileserver/staticfiles.go:271` only accepts ASCII letters, digits and the listed punctuation:

```go
func validWindowsShortNamePart(s string) bool {
	for _, c := range s {
		if (c >= 'a' && c <= 'z') ||
			(c >= 'A' && c <= 'Z') ||
			(c >= '0' && c <= '9') ||
			strings.ContainsRune(windowsShortNamePunctuation, c) {
			continue
		}
		return false   // ← any non-ASCII rune: "not a short name", so the request passes
	}
	return true
}
```

The diff's own test at `modules/caddyhttp/fileserver/staticfiles_test.go:200` locks that in as intended:

```go
			name: "non-ASCII short name shape",
			path: "/café~1.txt",
			want: false,
```

I ran the old expression and the new function on the same inputs. The PR closes the parent-component hole and opens the extended-character one:

```text
"/PROTEC~1/this-is-a-long-final-filename.txt" main rejects=false  PR rejects=true
"/CAFÉ~1.TXT"                                 main rejects=true  PR rejects=false
```

With default NTFS settings, generated 8.3 names are ASCII-only, so this choice is safe there. Short names with extended characters exist only when the volume or settings allow them (for example, the `NtfsAllowExtendedCharacterIn8dot3Name` setting). In that case this deny-list fails open, where the old any-tilde rule failed closed. Was dropping that coverage a deliberate decision about which volumes the guard has to protect?

> 🔧 **Fix:** Either state in the helper's doc comment that the guard covers only ASCII (default-generator) short names, or have any short-name-shaped component with a non-ASCII rune still get a 400. Ordinary long tilde names like `ordinary~name-with-long-suffix.txt` must keep being served.

---

What I checked: the portable `TestHasWindowsShortName` passes at head. The Windows regression test's parent-component case would fail with the old check (shown by the probe above), and CI runs it on `windows-latest`. No other copy of the short-name rule exists in the repository: the `try_files` matcher (`fileserver/matcher.go`) has no short-name guard of its own.
