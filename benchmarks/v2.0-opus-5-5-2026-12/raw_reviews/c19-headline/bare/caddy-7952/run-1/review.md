The change is mostly sound, but its new character allowlist is too strict, so some real 8.3 short names get past the check. Old behaviour rejected a few of these paths.

**Main issue (important):** `validWindowsShortNamePart` only accepts ASCII letters, digits and the listed punctuation. Windows can create short names with accented characters such as `É`. That happens on FAT/exFAT drives, on NTFS when `allowextchar` is turned on, and when a short name is set by hand with `SetFileShortName`. A component containing one of those characters is never recognised as a short name. I ran a small probe: `/RÉSUMÉ~1/secret.txt` and `/CAFÉ~1.TXT` both return `false`. The old check rejected both, because it refused any `~` when the final component was 12 bytes or shorter. So on those setups this is a regression that can get around file hiding. The test case `/café~1.txt → false` makes the gap permanent. The fix is to stop filtering by character class, or only exclude characters that can never appear in a short name (`+,;=[]`).

**Minor issue (nit):** spaces are also excluded. FAT allows a space in a short name set by hand, so `/MY F~1.TXT/x` passes the check (also confirmed in the probe). This is an edge case, but checking more loosely would be safer.

The rest of the change works as described:
- Every path component is now checked, not just the last one.
- `/` and `\` are both treated as separators.
- Trailing dots and spaces are trimmed from each component.
- Only digits are accepted after the `~`.

`TestHasWindowsShortName` passes and `go vet` with `GOOS=windows` is clean. I did not run the Windows-only regression test.
