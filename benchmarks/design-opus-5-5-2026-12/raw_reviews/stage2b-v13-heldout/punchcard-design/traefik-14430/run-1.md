## 🟢 Right shape.

Ready to merge on design grounds. Hand it to `/punchcard` for the runtime and test pass.

- ✅ **Owning layer:** the fix sits where the data was being lost. Before this change, the file provider's inlining loop at `pkg/provider/file/file.go:243` and `:303` threw away CA entries it couldn't read. Now it passes them through unchanged as the original `FileOrContent` value.
- ✅ **Single home for the policy:** `tls.Options` and `ServersTransport` already accept a CA given as a path. So the consumers that build the TLS configs, `buildTLSConfig` (`pkg/tls/tlsmanager.go:323`) and `createRootCACertPool` (`pkg/server/service/roundtripper.go:297`), keep deciding what to do with a path they can't read. The provider doesn't copy that decision.
- ✅ **No new boundary or drift risk:** `readCA` is a private helper that replaces two identical read-log-drop loops. It adds no new type, setting or interface, and both CA lists now go through the same code.
- ✅ **One purpose per diff:** the change only touches the CA read path, plus the migration note and tests. The certificate and key reads in the same function are untouched.