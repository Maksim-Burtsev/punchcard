4 findings (4 🟡 Nit):

1. 🟡 Nit `pkg/server/service/roundtripper.go:305`: A servers transport with an unreadable root CA still starts and still trusts the CAs it could read, which contradicts the new migration note. createRootCACertPool logs the read error and skips that entry, while buildTLSConfig fails on any unreadable clientAuth CA. Fix: return an error from createRootCACertPool so the transport fails when any rootCA cannot be read, or change the migration note to say only the unreadable CA is ignored.

   Failure scenario: rootCAs = ["/etc/ca-dir" (a directory), "/etc/good-ca.pem"] → the pool holds only good-ca. Backends signed by good-ca are still accepted, but docs/content/migration/v2.md says the transport 'rejects every backend certificate'. The TLS-option path fails hard for the same kind of input, so the two paths behave differently.

2. 🟡 Nit `pkg/provider/file/file.go:323`: A broken TLS option or servers transport stays broken after the CA file is fixed, until some unrelated config change. The kept path is only read again when routers or transports are rebuilt, and the file provider watches the config file, not the CA path. Fix: document that a config reload is needed after fixing permissions, or watch the CA paths that are kept.

   Failure scenario: An operator runs chmod 644 on a CA file that had no read permission. The dynamic config is unchanged, so no new message is sent and tlsManager.Get is never called again. Routers using the option keep the broken TLS closing route until the dynamic config changes some other way.

3. 🟡 Nit `pkg/provider/file/file.go:321`: Each unreadable CA is now logged twice. readCA logs 'Unable to read CA' when the file is loaded, and buildTLSConfig or createRootCACertPool logs the same failure again when it reads the kept path. Fix: lower the file-provider log to a warning or debug message that names the path, and leave the error to the consumer.

   Failure scenario: A directory in caFiles produces an 'Unable to read CA: read ...: is a directory' log line from the provider. It then produces a second 'building TLS config: read ...: is a directory' line for every router that uses the option, on every config reload.

4. 🟡 Nit `docs/content/migration/v2.md:1252`: The migration note says only 'the TLS option that references it' fails, without saying what happens when that option is `default`. In that case the default TLS config build fails, and every TLS router on the entry point that does not name its own options gets the broken TLS closing route. Fix: add that if the `default` TLS option has an unreadable caFile, all routers that use the default options stop accepting TLS.

   Failure scenario: tls.options.default.clientAuth.caFiles = ["/unreadable"] → tcp/manager.go gets nil from defaultTLSConf. Every HTTPS router without explicit options stops serving TLS. Before this change, client auth was silently turned off for them instead.

I found only these 4 issues, below the target of 5, and all of them are minor. The core change looks correct: an unreadable CA is now kept, so the TLS options and servers transports that use it fail closed. No CLAUDE.md files apply to this code, so there are no conventions findings.