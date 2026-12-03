4 findings (1 🔴 Important, 2 🟣 Pre-existing, 1 🟡 Nit):

1. 🔴 Important `modules/caddyhttp/fileserver/staticfiles.go:271`: Short names that contain non-ASCII characters are no longer rejected, so Windows can still resolve the short alias and bypass `hide` rules. When NTFS builds a short name it keeps characters that exist in the OEM code page (for example É, Ü, Ñ) and stores the result as Unicode. `validWindowsShortNamePart` only accepts ASCII letters, digits and a small punctuation set, so a short name like `CAFÉ~1.TXT` returns false; the old check rejected it. Fix: treat any rune above 127 as a valid short-name character, or reject any component that has a base of 8 bytes or less followed by `~<digits>`, whatever characters it contains.

   Failure scenario: On Windows, `hide` lists `C:\site\protégé-secrets.txt`. NTFS gives it the short name `PROTÉG~1.TXT`. A request for `GET /PROT%C3%89G~1.TXT` passes `hasWindowsShortName` because `É` is not ASCII. `fs.Stat` resolves the short name, and `fileHidden` compares against the long name, which does not match, so the hidden file is served.

2. 🟣 Pre-existing `modules/caddyhttp/fileserver/staticfiles.go:335`: The short-name check only looks at `r.URL.Path`. The root, which can contain request placeholders such as `{http.request.host}` or `{http.request.uri.path.N}`, is joined in later without any check. A short name placed in the root expansion goes past the filter and reaches `fs.Stat`. Fix: run `hasWindowsShortName` and the ADS check on the final `filename`, or at least on the expanded root, as well as on the request path.

   Failure scenario: On Windows, the config is `root * C:/sites/{http.request.host}`. A request with `Host: PROTEC~1` resolves to the short alias of a long directory name. The URL-path check never sees it, so path-based `hide` entries written with the long name do not match.

3. 🟣 Pre-existing `modules/caddyhttp/fileserver/matcher.go:388`: The `file` / `try_files` matcher builds candidate paths from request placeholders and stats them on Windows with no short-name or ADS check. That lets a request test whether short names exist, and can rewrite to a short-name path. ServeHTTP catches only rewrites that land in `r.URL.Path`. Fix: share `hasWindowsShortName` with the matcher and skip candidates whose expanded path contains a short-name component.

   Failure scenario: On Windows, the config is `try_files {path} /index.html`. Requesting `/SECRET~1.TXT` answers differently (the matcher matches and the file server returns 400) from a short name that does not exist (falls back to `/index.html`). This tells the client whether a hidden file exists.

4. 🟡 Nit `modules/caddyhttp/fileserver/staticfiles_test.go:201`: The test case `non-ASCII short name shape` (`/café~1.txt` expected false) treats non-ASCII 8.3-shaped names as safe. That locks in the bypass from the first finding. Real NTFS short names can contain OEM extended characters, so a name with this shape can really be a short alias. Fix: change the expectation, or add a case such as `/CAFÉ~1.TXT` that must return true, and change the Windows integration test to match.

   Failure scenario: If the validator is fixed to accept OEM extended characters, this test fails. As written, it keeps the non-ASCII short-name bypass in place.
