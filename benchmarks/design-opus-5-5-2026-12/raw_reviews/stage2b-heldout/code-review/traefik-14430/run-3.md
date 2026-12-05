The diff is small and the fail-closed logic holds up. Unreadable `caFiles` make `buildTLSConfig` return an error, and the router then installs a closing route (or a broken-TLS route). Unreadable `rootCAs` leave a smaller or empty cert pool, so backend verification fails. I found no blocking correctness bug; the four findings below are pre-existing issues or nits. No CLAUDE.md files exist in the repo, so the conventions check found nothing.

5 findings (2 🟣 Pre-existing, 3 🟡 Nit):

1. 🟣 Pre-existing `pkg/provider/file/file.go:252`: A TLS store's default certificate is still silently skipped when its cert or key file exists but cannot be read. The same is true for a servers transport client certificate. The `continue` branches in the TLS stores loop and the ServersTransport certificates loop (around lines 257-270 and 282-295) log the error and leave or drop the entry, so they stay fail-silent while the PR makes CAs fail closed. Fix: decide whether these paths should fail closed the same way, or document why they differ.

   Failure scenario: `tls.stores.default.defaultCertificate.certFile` points at a file that exists but has mode 000. The file provider logs and continues, and the store keeps the raw path. The servers transport then drops the client cert entirely, and backend mTLS fails with no config error.

2. 🟣 Pre-existing `pkg/server/service/roundtripper.go:305`: The rootCAs consumer still logs and skips a CA it cannot read instead of failing. The transport is built with whichever CAs it could read, and no config error is surfaced. `createRootCACertPool` also ignores the `AppendCertsFromPEM` result. With this PR the fail-closed guarantee for rootCAs depends on that pool being empty or smaller. Nothing marks the servers transport as broken, so users only see TLS handshake failures. Fix: have `createRootCACertPool` return an error, or at least report a failed append, so the transport is flagged instead of quietly running on a partial pool.

   Failure scenario: `rootCAs = ["/etc/ca-dir", "/etc/ok.pem"]`. The pool contains only `ok.pem`, so backends signed by the CA the user expected fail with x509 unknown authority. The only signal is an error log from `createRootCACertPool`.

3. 🟡 Nit `docs/content/migration/v2.md:1254`: The migration note says a servers transport that references an unreadable CA 'rejects every backend certificate'. That is only true when every rootCAs entry is unreadable. `createRootCACertPool` skips the unreadable entry and keeps the readable ones. Fix: reword to say that certificates signed by the unreadable CA are no longer trusted, and that a transport whose only rootCAs are unreadable rejects every backend certificate.

   Failure scenario: A user has one unreadable and one valid rootCA and reads the note. They expect all backends to fail, but backends signed by the valid CA still work, which contradicts the documentation.

4. 🟡 Nit `pkg/provider/file/file.go:321`: The new error log 'Unable to read CA' does not name the TLS option or servers transport that references the CA. The old code also only logged err, but `readCA` now centralizes the message, so this is the place to add context. Fix: pass the option or transport name, or use a logger with that field set, so operators can find the broken reference.

   Failure scenario: With several TLS options and transports configured, the log shows only 'Unable to read CA: read /x: is a directory'. The operator cannot tell which option or transport now fails closed.

5. 🟡 Nit `pkg/server/service/roundtripper_test.go:183`: The new tests `TestUnreadableRootCA` and the `cadir` case in `TestClientAuth` only exercise consumer code this PR leaves unchanged, so they pass on the base commit as well. Only `TestTLSUnreadableCAFilesAreKept` covers the file provider change. No test covers the permission-denied case the PR description mentions (a file without read permission). Fix: add a file-provider test with a chmod 000 file (skipped when running as root or on Windows).

   Failure scenario: A regression in the file provider that turns permission-denied files back into dropped entries would not be caught. The directory case alone does not cover the `os.ReadFile` permission-error path.