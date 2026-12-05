## 🟢 Right shape.

The change can go ahead to `/punchcard` for correctness testing. Nothing in it is a structural problem that should block the merge.

I ran all five lenses over `3a460a7e..HEAD` (`pkg/provider/file/file.go`, three test files, and the v2 migration note). These are the architectural facts I checked in the code at `HEAD`:

- [x] **The decision now sits with the code that owns it.** Before this change, the file provider decided on its own to drop a CA it could not read, which silently turned off client auth and root-CA pinning further down. Now `readCA` (`pkg/provider/file/file.go:318`) keeps the original `FileOrContent` value. The code that builds the TLS settings then makes the call:
  - `buildTLSConfig` re-reads the CA and returns the error (`pkg/tls/tlsmanager.go:326-328`).
  - `createRootCACertPool` (`pkg/server/service/roundtripper.go:297`) skips the unreadable entry. Because `len(cfg.RootCAs) > 0` (`roundtripper.go:138`), it still returns a non-nil pool, so the transport only trusts the CAs it could read.

  The provider simply stops doing its own error handling.
- [x] **The new helper is justified.** `readCA` has two real callers, `file.go:244` (`clientAuth.caFiles`) and `file.go:304` (`serversTransports.rootCAs`). It replaces two identical inline blocks of read, log, then `continue`. It is a small private function with no interface and no setting.
- [x] **Nothing is cached or duplicated.** The CA value is just passed through. No flag or mirror copy is added. `FileOrContent.Read()` (`pkg/tls/certificate.go:218`) stays the only place that tells a path from inline content, and the consumers call that same method again.
- [x] **The change is narrow and doesn't affect other providers.** A repo-wide grep for `.Read()` calls outside tests finds pre-reads only in the file provider. The Kubernetes CRD provider builds `CAFiles` and `RootCAs` from secrets (`pkg/provider/kubernetes/crd/kubernetes.go:382`, `:982`) and never touches this code. The certificate and default-certificate reads in the same function are left alone. Dropping a certificate there fails closed anyway, because no certificate is served.
- [x] **The diff does one thing.** It changes behaviour without bundling a restructuring. Each consumer has a test that pins its fail-closed behaviour (`TestClientAuth` case `cadir`, `TestUnreadableRootCA`). The migration note documents the change for users.