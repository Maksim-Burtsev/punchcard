## 🟡 Right shape, notes #1.

You can merge this. The check stays in the same Windows-only block of `FileServer.ServeHTTP` where it already was, and the new helper is a small local function. There is one non-blocking note: the rule for how Windows splits and trims path components now lives in two places.

---

### 🟡 1 · A second copy of the Windows path-component rules sits beside `caddyhttp.normalizeWindowsPath`

`modules/caddyhttp/fileserver/staticfiles.go:288` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

Both copies are security guards against path spoofing on Windows. The rule is: either slash separates components, and each component drops trailing dots and spaces. If the rule changes in one copy, the other stays wrong without any error.

In `modules/caddyhttp/fileserver/staticfiles.go:287-291`, the new helper writes the rule out by hand:

```go
func hasWindowsShortName(p string) bool {
	for _, component := range strings.FieldsFunc(p, func(r rune) bool {
		return r == '/' || r == '\\'          // ← both separators, re-encoded here
	}) {
		component = strings.TrimRight(component, ". ")   // ← per-component trailing dot/space rule, re-encoded here
```

The `caddyhttp` package already has this rule. It is written down as "the way the Windows filesystem resolves" a request path, and three call sites use it: `matchers.go:436`, `matchers.go:820` and `urlpatternmatcher.go:118`. See `modules/caddyhttp/matchers.go:672-683`:

```go
func normalizeWindowsPath(p string) string {
	if runtime.GOOS != "windows" {
		return p
	}
	p = strings.ReplaceAll(p, `\`, "/")              // ← same separator rule
	segments := strings.Split(p, "/")
	for i, s := range segments {
		if s == "." || s == ".." {
			continue
		}
		segments[i] = strings.TrimRight(s, ". ")     // ← same per-component trim
	}
```

The best case for the author's version: `normalizeWindowsPath` is unexported, and it does nothing on non-Windows builds. That would break the helper's portable tests in `staticfiles_test.go`. Both points are reasons to export the function's OS-independent core, not reasons to copy it. The blast radius is internal and the change is easy to undo, so this is a note, not a blocker.

> 🧭 **Alternative:** In `caddyhttp`, split `normalizeWindowsPath` into a GOOS check plus an exported function that works on any OS (for example, `caddyhttp.WindowsPathComponents(p) []string`, or an exported normalizer without the OS gate). `fileserver` already imports `caddyhttp` (`staticfiles.go:38`), so `hasWindowsShortName` can loop over that function's output and keep only the 8.3 base/extension/`~N` check. Three things must keep working: the matcher call sites behave the same on Windows, they still do nothing elsewhere, and the new portable `hasWindowsShortName` tests still run on every OS.