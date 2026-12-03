The change fixes the reported problem, but it opens a new gap for short names that contain non-ASCII characters.

**What works:** `hasWindowsShortName` now checks every path component, not just the last one. It treats `/` and `\` as separators and strips trailing dots and spaces from each component. A request like `/PROTEC~1/long-filename.txt` is now rejected. `TestHasWindowsShortName` passes, and `go vet` with `GOOS=windows` is clean. I didn't run the Windows-only test file.

**The gap:** The new check is narrower than the old one.
- **Allowed characters:** it only counts a component as a short name if every character is an ASCII letter, a digit, or one of a fixed set of punctuation marks.
- **Length:** it measures the 8-character name and 3-character extension limits in bytes of the UTF-8 encoding, so an accented letter counts as 2.

Real short names can contain accented letters. Windows generates them on FAT/FAT32 drives and on NTFS when the `NtfsAllowExtendedCharacterIn8dot3Name` setting is on. So a request like `/ÄRGERP~1/secret.txt` passes the new check. That lets someone reach a file hidden under its long name, `Ärger privat`. The old check (last component at most 12 bytes and a `~` anywhere in the path) rejected this request.

The new tests treat this as intended: `café~1.txt` is expected to pass the check, and the Windows test expects it to be served normally.

**Suggested fix:** treat any non-ASCII character as allowed in a short name, and count lengths in characters rather than bytes.
