Diff read and consumers checked (`tlsmanager.buildTLSConfig`, `roundtripper.createRootCACertPool`). Writing up the review now.

## 🟢 Right shape.

This can merge on design grounds; next, send it to `/punchcard` for runtime and edge-case checks.

- ✅ **The fix is in the layer that caused the problem.** Before this change, the file provider's pre-read loops at `pkg/provider/file/file.go:243` and `pkg/provider/file/file.go:303` dropped any entry they could not read. Now they keep the original `FileOrContent` value. That value is the same path form the downstream consumers already accept: `pkg/tls/tlsmanager.go:326` and `pkg/server/service/roundtripper.go:305` both call `Read()` on each entry themselves. So the fix is at the source, and the generic consumers are not given a new workaround.
- ✅ **The new code has one home.** The two duplicated read-and-log blocks for CAs are merged into one private helper, `readCA` (`pkg/provider/file/file.go:318`). Its doc comment explains why the original value is kept. The helper adds no new type, interface or setting.
- ✅ **The diff does one thing.** It changes provider behaviour for CA entries only, and adds a migration note in `docs/content/migration/v2.md`. The certificate and default-certificate pre-read loops in the same function are left alone, and nothing else is restructured.
- ✅ **No new state or second source of truth.** The config structs keep the same fields and shape; an entry just stays as a path when it can't be read.