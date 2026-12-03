## 🟡 Ship with care.

Nothing here blocks the merge. The fix for parent-directory short names is real and tested. Before merging, the author should confirm one thing: the second commit stops rejecting some short-name requests that `main` rejected, and the guard now depends on how accurately it models the NTFS short-name generator.

### 🔵 1 · The second commit makes the short-name guard fail open for names outside its ASCII model

`modules/caddyhttp/fileserver/staticfiles.go:269` · On Windows, any 8.3 alias that NTFS can produce but this character list leaves out now reaches the file system. That includes non-ASCII OEM-codepage names and space-containing short names set with `fsutil`. Before this change, `main` rejected those requests with 400.

The diff replaces "short final component that contains `~`" with an exact-syntax check. The allowed characters are ASCII letters, digits and this punctuation set:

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
}
```

If a component fails that check, the loop skips it at `staticfiles.go:292`. No rejection is recorded:

```go
		base, extension, hasExtension := strings.Cut(component, ".")
		if len(base) > 8 || !validWindowsShortNamePart(base) ||
			(hasExtension && (len(extension) > 3 || !validWindowsShortNamePart(extension))) {
			continue
		}
```

I ran the old predicate and the new `hasWindowsShortName` side by side on the same inputs:

```
# main vs this PR
"/BÜCHE~1.TXT"                                main=true  PR=false
"/MY F~1.TXT"                                 main=true  PR=false
"/PROTEC~1/this-is-a-long-final-filename.txt" main=false  PR=true
"/DIRECT~1.TXT"                               main=true  PR=true
```

The goal of serving ordinary names that contain a tilde was deliberate (it is in the PR description, and `café~1.txt` is asserted to be served). What the description does not say is that this goal changes the guard's posture: it used to over-reject, and now it under-rejects anything the model gets wrong.

I could not confirm on Windows which non-ASCII characters NTFS keeps when it generates short names; that depends on the OEM code page. Is ASCII-only actually complete for the locales Caddy runs on?

> 🔧 **Fix:** State the guard's failure posture explicitly. Either keep rejecting tilde components that are short-name-shaped but outside the ASCII model, or document why NTFS can never produce or resolve such an alias. Rejecting parent components must keep working, and long ordinary tilde names must still be served.

---

Out of scope, but worth a look: the guard is a filter on the request's syntax. The hide check still compares unresolved request paths, so any alias form this filter misses (now or later) gets past file hiding. Resolving the path to its long form before the hide check would close that whole class.
