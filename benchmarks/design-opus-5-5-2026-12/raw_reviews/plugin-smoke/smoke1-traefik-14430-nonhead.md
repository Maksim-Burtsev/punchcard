## 🟢 Right shape.

Nothing failed the design gate, so this can go to `/punchcard` for the executed regression check.

- ✅ **The fix sits in the layer that caused the fault.** Before this change, the file provider's inline pre-pass dropped CA entries it couldn't read. Now it keeps the original value (`pkg/provider/file/file.go:318-326`). The consumers that already own CA validation, `tlsmanager.go:325` and `roundtripper.go:304`, still make the final decision.
- ✅ **CA reading has one home in the provider.** The two copied read-log-drop loops for `clientAuth.caFiles` and `rootCAs` are replaced by one `readCA` helper. The helper is private to the provider and isn't a speculative abstraction.
- ✅ **It follows the existing pattern.** It reuses the existing `tls.FileOrContent.Read()` (`pkg/tls/certificate.go:218`) and adds no new type, setting or wrapper. The certificate and key loops nearby keep their current behavior and are not part of this change.
- ✅ **The diff does one job.** It changes one behavior and adds a matching v2.11.65 migration note and tests for the provider and both consumers. There's no unrelated restructuring mixed in.