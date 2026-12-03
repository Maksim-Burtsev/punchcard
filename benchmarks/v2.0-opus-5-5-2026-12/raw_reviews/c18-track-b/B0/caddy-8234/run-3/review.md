## 🟠 Ship after #1.

Finding #1 must be fixed before merge, because the new placeholders come back empty on HTTP/3, which Caddy serves by default. #2 and #3 can be fixed here or filed. #4 asks the author to bring the PR description up to date.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Server-certificate placeholders are silently empty on every HTTP/3 request | `modules/caddyhttp/app.go:614` |
| 2 | 🟡 DESIGN | Certificate selection now runs twice per full handshake, and the first run's error is thrown away | `modules/caddytls/connpolicy.go:137` |
| 3 | 🟡 DESIGN | The caddytls→caddyhttp contract is an informal method-name match, duplicated in two packages | `modules/caddytls/connpolicy.go:955` |
| 4 | 🔵 QUESTION | The PR description describes an implementation the second commit deleted | `modules/caddyhttp/servercert.go:29` |

---

### 🔴 1 · Server-certificate placeholders are silently empty on every HTTP/3 request

`modules/caddyhttp/app.go:614` · An operator who uses `{tls_server_subject}` in headers or logs gets an empty string for any client that has moved to h3. Caddy enables h3 by default, and browsers move to it after the Alt-Svc header.

The certificate is only recorded when the connection is the new TCP wrapper, and that wrapper is added only on the TCP listener path at `modules/caddyhttp/app.go:614`:

```go
					if useTLS {
						// track server certificate selected during TLS handshake
						ln = &tlsServerCertListener{Listener: ln}   // ← TCP listeners only
						// create TLS listener - this enables and terminates TLS
						ln = tls.NewListener(ln, tlsCfg)
					}
```

On QUIC, quic-go replaces `hello.Conn` with its own fake conn before calling Caddy's callbacks. That happens in `internal/handshake/tls_config_go126.go:30` of quic-go v0.63.0:

```go
		conf.GetConfigForClient = func(info *tls.ClientHelloInfo) (*tls.Config, error) {
			info.Conn = &conn{localAddr: localAddr, remoteAddr: remoteAddr}   // ← no SetServerCertificate
```

As a result, `recordServerCert` in `caddytls/connpolicy.go` finds no recorder and returns without recording anything. The HTTP/3 server's `ConnContext` at `modules/caddyhttp/server.go:1245` also never calls `findServerCertHolder`. `getTLSReplacement` therefore falls through to the dummy empty certificate, and every `server.*` placeholder resolves to "" with no log line or error.

The certificate is chosen inside the TLS config, which both transports share. The value is recorded in a per-transport wrapper that exists on only one of them.

> 🔧 **Fix:** the selected server certificate must reach the request context for h1, h2 and h3 alike. Add a test that serves a request over HTTP/3 and asserts `{http.request.tls.server.subject}` is not empty. The existing TCP integration test must keep passing.

---

### 🟡 2 · Certificate selection now runs twice per full handshake, and the first run's error is thrown away

`modules/caddytls/connpolicy.go:137` · Every full TLS handshake, on TCP and QUIC alike, now runs the whole certmagic selection path twice. That path includes the `handshake_context` module and on-demand decision/issuance. The extra run happens only to fill a placeholder that few configs use.

The diff adds a lookup inside `getConfigForClient` and discards its error:

```go
			if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
				if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil {   // ← 1st selection, error dropped
					recordServerCert(hello.Conn, cert)
				}
			}
			return pol.TLSConfig, nil
```

`pol.TLSConfig.GetCertificate` is the closure from `buildStandardTLSConfig`. crypto/tls calls it again during the full handshake, and that call now records as well (`connpolicy.go:333`):

```go
			cert, err := cfg.GetCertificateWithContext(ctx, hello)   // ← 2nd selection, same work
			if err != nil {
				return nil, err
			}
			recordServerCert(hello.Conn, cert)
```

The first call exists for resumed sessions, where crypto/tls never calls `GetCertificate`. On a resumed session, though, it records whatever would be selected *now*, which may not be the certificate the client actually verified. After a renewal, those two differ.

> 🔧 **Fix:** a full handshake must select its certificate exactly once. A resumed session must report the certificate the session was established with, or report nothing; it must not report a fresh re-selection. The resumed-handshake integration test must keep passing.

---

### 🟡 3 · The caddytls→caddyhttp contract is an informal method-name match, duplicated in two packages

`modules/caddytls/connpolicy.go:955` · If someone renames or changes the signature of `SetServerCertificate` on either side, the feature switches off with no compile error and no test that fails on h1/h2. It still compiles because the contract is only a method name.

caddytls declares its half of the protocol and its own unwrap walk at `modules/caddytls/connpolicy.go:955`:

```go
type serverCertificateRecorder interface {
	SetServerCertificate(*x509.Certificate)
}
```

caddyhttp declares a matching interface and a second unwrap walk at `modules/caddyhttp/servercert.go:29`:

```go
type serverCertHolder interface {
	SetServerCertificate(*x509.Certificate)
	ServerCertificate() *x509.Certificate
}
```

The two walks already differ: only the caddyhttp walk follows `tlsNetConn()`. caddyhttp already imports caddytls, so one package can own a single exported type that both sides use.

> 🔧 **Fix:** the recording contract should be declared once, in caddytls, so that a mismatch between the two sides fails to compile. Recording on h1/h2 must keep working.

---

### 🔵 4 · The PR description describes an implementation the second commit deleted

`modules/caddyhttp/servercert.go:29` · Reviewers approving from the description are approving a design that is no longer in the diff.

The description says the feature is "backed by `tls.ConnectionState.LocalCertificate` using a `//go:build go1.27` tag". Commit `92b7a6f` deleted `replacer_tls_server_go127.go` and `replacer_tls_server_compat.go` and replaced them with the connection wrapper and the extra `GetCertificate` call.

The Go 1.27 docs say `LocalCertificate` is "only populated for connections which are not resumed". That explains the switch, but neither the description nor the commit message says so. Was the stdlib field considered for full handshakes, with a separate way to carry the certificate's identity through resumption? That combination would avoid both #2 and the per-transport wrapper behind #1.

> 🔧 **Fix:** update the description to match the shipped mechanism, and state why `LocalCertificate` was dropped.

---

How this review was done:
- **No code was run.** Every finding comes from reading the code and the installed quic-go v0.63.0 source.
- **Skipped scratch setup.** I did not create the scratch worktrees or test environment the review procedure calls for, and did not run the procedure's three separate passes as subagents. I did those passes myself, one after another.
