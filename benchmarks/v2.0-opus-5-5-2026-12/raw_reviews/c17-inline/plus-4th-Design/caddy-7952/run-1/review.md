## 🟡 Ship with care.

Nothing here blocks the merge. #1 asks whether the short-name guard should let through names it doesn't recognise, and it's worth answering before the next change to this guard.

### 🔵 1 · The short-name guard now lets through any short name it doesn't model

`modules/caddyhttp/fileserver/staticfiles.go:292` · On a Windows host whose NTFS volume allows extended characters in 8.3 names, a short alias like `CAFÉBA~1` gets past the guard. This is the hide-bypass the guard exists to stop.

The new helper in `hasWindowsShortName` skips any component that isn't a strict ASCII 8.3 shape:

```go
		base, extension, hasExtension := strings.Cut(component, ".")
		if len(base) > 8 || !validWindowsShortNamePart(base) ||
			(hasExtension && (len(extension) > 3 || !validWindowsShortNamePart(extension))) {
			continue // ← anything outside the ASCII allowlist is treated as "not a short name"
		}
```

The Windows test fixes that choice in place: it requires a non-ASCII tilde name to be served, at `modules/caddyhttp/fileserver/staticfiles_windows_test.go:37`:

```go
		"café~1.txt",
```

I ran the old expression and the new helper on the same paths in a throwaway worktree:

```
"/CAFÉBA~1/secret.txt" main rejects=true  PR rejects=false
"/PROTEC~1/secret.txt" main rejects=true  PR rejects=true
"/my f~1.txt"          main rejects=true  PR rejects=false
```

The old check failed closed. Any short final component containing `~` was refused, so a gap in its model of Windows cost a false 400. The new check fails open: any 8.3 form the allowlist doesn't describe is now served. Windows has one such form: `fsutil behavior set allowextchar 1` (`NtfsAllowExtendedCharacterIn8dot3Name`) lets generated short names keep extended characters, so `CAFÉBA~1` would be a real alias that this check accepts. The description deliberately keeps ordinary tilde names that "do not match 8.3 alias syntax". Was it also intended that the guard trusts its own model of that syntax over the host's actual configuration?

> 🔧 **Fix:** the guard must refuse every component the host could resolve as a short alias, including extended-character aliases when the volume allows them. The parent-component rejection added here must keep working, and the long tilde filenames the description wants to keep must stay accessible.
