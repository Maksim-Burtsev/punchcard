I found one issue in this range. The main change works as described: the check now looks at every path component, so a short-name parent directory followed by a long filename (`/PROTEC~1/long-filename.txt`) is rejected.

**The issue: short names with non-ASCII letters slip through.** The second commit (`2ed263eb`) only treats a component as a short name if it contains just ASCII letters, digits and a set of punctuation. It also counts the 8-character and 3-character limits in bytes, so an accented letter counts as two. But short names can contain accented letters such as Ü or É:
- FAT32 and exFAT drives keep them when they generate short names.
- NTFS keeps them when the `NtfsAllowExtendedCharacterIn8dot3Name` setting is on. It's off by default, which is why I rate this plausible rather than confirmed.

On such a drive, a request for `/MÜLLER~1.TXT` gets past the check, Windows resolves it to the real long name, and the `hide` list can be bypassed. Some cases worked before and are now broken: `/CAFÉ~1.TXT` was rejected by the old check and is now allowed. The test case `/café~1.txt → false` locks this behaviour in.

The simplest fix is to treat any character above ASCII as allowed in a short name, and to count length in characters rather than bytes. The `café` test cases would then need to change.

**Checks run:**
- `TestHasWindowsShortName` passes.
- `go vet` for Windows on the fileserver package is clean.
- I didn't run the Windows-only file-server test, since this isn't a Windows machine.
