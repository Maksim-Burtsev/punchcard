## 🟢 Right shape.

Nothing structural blocks this. Hand it to `/punchcard` to check runtime behaviour.

- ✅ **Fixed where the fault is.** The CA entry used to be dropped in the file provider's CA resolution loops (`pkg/provider/file/file.go:243` and `pkg/provider/file/file.go:303`), and that is where the change lands. Neither consumer (`buildTLSConfig` in `pkg/tls/tlsmanager.go:318`, `createRootCACertPool` in `pkg/server/service/roundtripper.go:297`) is touched.
- ✅ **One shared helper.** Both CA loops now call a single `readCA` helper (`pkg/provider/file/file.go:318`) instead of keeping two copies of the read-log-skip code.
- ✅ **Same shape as other sources.** On a failed read the provider now passes the original `FileOrContent` path through, unresolved. That is already how the static-config transport hands `RootCAs` to the same consumer (`pkg/provider/traefik/internal.go:356`), so no new kind of value reaches the consumers.
- ✅ **One change per diff.** It contains a single behaviour change, plus a v2.11 migration note and new tests at both consumers (`pkg/tls/tlsmanager_test.go`, `pkg/server/service/roundtripper_test.go`). No refactoring is mixed in.