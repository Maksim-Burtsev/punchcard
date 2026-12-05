## 🟢 Right shape.

Nothing in the design blocks merging. Hand it to `/punchcard` for the runtime and correctness pass.

I checked these facts in the code at `HEAD`:

- **The fix is in the right layer.** The fail-open came from the file provider dropping CA entries it couldn't read. The old code at `pkg/provider/file/file.go:243-246` and `:303-307` did `continue` on a read error, so a TLS option could end up with zero `CAFiles` and quietly lose client auth. The change puts the fix in that same loop by keeping the entry. It doesn't add special cases to `pkg/tls` or `pkg/server/service`.
- **Passing a path downstream is normal for this type.** The new `readCA` at `pkg/provider/file/file.go:318-326` hands back the original value when it can't read the file. Downstream code already expects `tls.FileOrContent` to be either a path or inline content:
  - `FileOrContent.Read` at `pkg/tls/certificate.go:218-230` reads it either way.
  - `pkg/provider/traefik/internal.go:356` already passes the static `RootCAs` through as paths.
- **Both consumers already reject a bad CA, and tests now pin that.**
  - `buildTLSConfig` at `pkg/tls/tlsmanager.go:325-329` returns an error when `caFile.Read()` fails. The new `cadir` case in `pkg/tls/tlsmanager_test.go` covers this.
  - `createRootCACertPool` at `pkg/server/service/roundtripper.go:297-314` still returns an empty pool that is not nil. That means it doesn't fall back to the system roots. The new `TestUnreadableRootCA` in `pkg/server/service/roundtripper_test.go` pins this, so if someone later changes the consumer in a way that reopens the gap, that test should catch it.
- **The new helper is worth having.** `readCA` replaces two identical copies of the read-and-log-or-drop loop (CA files and root CAs) and has no other job. It doesn't add an interface, config option or lookup step.
- **The change is one coherent thing.** There are two commits, `56e27e9` and `251cf65`, touching one provider file, tests for the two consumers, and a migration note in `docs/content/migration/v2.md`. No refactoring is mixed in with the behavior change. Only one earlier commit touched `file.go`, so it isn't being patched over and over.