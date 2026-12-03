## 🟡 Ship with care.

Nothing blocks the merge. Finding #1 asks whether the new ASCII-only character set is meant to let some short names through that `main` used to reject, since this guard is what stops requests from getting around file hiding.

### 🔵 1 · The narrower short-name test now lets non-ASCII short names reach the file system

`modules/caddyhttp/fileserver/staticfiles.go:271` · On Windows, a server that hides a directory or file can be reached through a short-name alias with an extended character. `main` rejected that alias and this PR serves it.

The diff replaces "any `~` in a short final component" with a precise check: each part of the 8.3 name must use only these characters.

```go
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

The new tests in `modules/caddyhttp/fileserver/staticfiles_test.go:200` make that alphabet part of the contract:

```go
			name: "non-ASCII short name shape",
			path: "/café~1.txt",
			want: false,
```

I put the old expression and `hasWindowsShortName` side by side in a throwaway test on the PR head:

```
probe_test.go:13: "/CAFÉLO~1/secret.txt"   main rejects=true  this PR rejects=false
probe_test.go:13: "/PROTEC~1/secret.txt"   main rejects=true  this PR rejects=true
```

8.3 names can hold OEM code-page characters, for example on FAT volumes or with NTFS `allowextchar` turned on. I could not confirm on Windows which of those setups produce such names for Caddy's file system. Where they do, the old over-broad check failed closed. The new one fails open on any character it doesn't list, and that turns a few false 400s into a way around hiding. Was dropping that safety margin to serve names like `café~1.txt` a deliberate trade?

> 🔧 **Fix:** Any component that might be a Windows short-name alias is still rejected, including ones with non-ASCII characters. Ordinary long tilde names like `ordinary~name-with-long-suffix.txt` and the PR's new parent-component case keep their current results.

---

Out of scope, but worth a look: the `file` matcher (`try_files`) in `modules/caddyhttp/fileserver/matcher.go` doesn't run the ADS or short-name check. It runs `strictFileExists` on paths built from the request, so a short name can still decide which file gets picked. This was already true before this PR.
