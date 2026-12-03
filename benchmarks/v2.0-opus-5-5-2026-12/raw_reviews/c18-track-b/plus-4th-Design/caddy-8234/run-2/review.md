## 🟠 Ship after #1.

Finding #1 must be fixed before merge: the change now runs certificate selection a second time on every TLS handshake. #2–#4 are design debt worth closing in this PR, #5 asks why the PR description and the code disagree, and #6 lists missing tests.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Every handshake now runs certificate selection a second time, and resumed connections report a certificate the client may never have received | `modules/caddytls/connpolicy.go:137` |
| 2 | 🟡 DESIGN | Server-certificate placeholders are silently empty over HTTP/3 and behind listener wrappers placed after TLS | `modules/caddyhttp/servercert.go:70` |
| 3 | 🟡 DESIGN | Recording and reading the certificate depend on an unwritten agreement between two packages, with two different unwrap loops | `modules/caddytls/connpolicy.go:975` |
| 4 | 🟡 DESIGN | The refactor also changes existing client-certificate placeholders, without saying so | `modules/caddyhttp/replacer.go:580` |
| 5 | 🔵 QUESTION | The description promises a Go 1.27 `LocalCertificate` build tag that the diff doesn't contain | `modules/caddyhttp/servercert.go:70` |
| 6 | 🟡 DESIGN | The new server-certificate wiring is mostly untested | `modules/caddyhttp/replacer_test.go` |

---

### 🔴 1 · Every handshake now runs certificate selection a second time, and resumed connections report a certificate the client may never have received

`modules/caddytls/connpolicy.go:137` · Every TLS connection served through `ConnectionPolicies.TLSConfig` now pays for an extra certificate lookup, and that lookup can have side effects such as on-demand issuance. When the lookup fails, the error is dropped.

The diff adds an early `GetCertificate` call inside `getConfigForClient`. crypto/tls then calls `GetCertificate` again on the config this function returns:

```go
			if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
				if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil { // ← extra lookup; error dropped
					recordServerCert(hello.Conn, cert)
				}
			}
			return pol.TLSConfig, nil
```

Two finders measured this over real loopback handshakes, counting `GetCertificate` calls on base and on head:

| connection | base | this PR |
|---|---|---|
| TLS 1.3, full handshake | 1 | 2 |
| TLS 1.3, resumed | 0 | 1 |
| TLS 1.2, full handshake | 1 | 2 |
| TLS 1.2, resumed | 1 | 2 |

The callee is the closure built in `buildStandardTLSConfig`, which already records the certificate. Inside certmagic it runs the `HandshakeContext` modules, the on-demand `DecisionFunc` and `ask` permission check, and possibly issuance (which can block for minutes). All of that now runs twice per full handshake, and on resumptions where it never ran before. When the first call's issuance fails, the second call starts its own attempt. Calling the same function twice also opens a gap between the certificate recorded and the one presented. With a stub that returns certificate A twice and then B (standing in for a renewal), the finder's run printed `handshake 1 resumed=true ... recorded=B presented=A`. On TLS 1.3 resumption, this early call is the only thing that records anything. So after a rotation, `{http.request.tls.server.*}` names a certificate that never authenticated that session. The cost also lands on users who never use these placeholders: HTTP/3 and plugins that call `TLSConfig` pay for both lookups and record nothing.

> 🔧 **Fix:** certificate selection runs at most once per handshake and never on a resumed handshake. Resumed connections report the certificate the session was authenticated with, or nothing. The existing full-handshake and resumption behavior, including on-demand TLS, stays unchanged.

---

### 🟡 2 · Server-certificate placeholders are silently empty over HTTP/3 and behind listener wrappers placed after TLS

`modules/caddyhttp/servercert.go:70` · Sites served over HTTP/3, or with a listener wrapper placed after `tls`, get empty `{http.request.tls.server.*}` values. The client-certificate placeholders work on those same requests.

Client TLS data reaches the request through `r.TLS`, which is populated on every transport. The new values instead come from walking the conn chain:

```go
func findServerCertHolder(c net.Conn) serverCertHolder {
	for c != nil {
		if h, ok := c.(serverCertHolder); ok {
			return h
		}
		if u, ok := c.(interface{ tlsNetConn() net.Conn }); ok {
			c = u.tlsNetConn()
		} else if u, ok := c.(interface{ Unwrap() net.Conn }); ok {
			c = u.Unwrap()
		} else if u, ok := c.(interface{ NetConn() net.Conn }); ok {
			c = u.NetConn()
		} else {
			break // ← an ordinary wrapper that embeds net.Conn ends the walk here
		}
	}
	return nil
}
```

A finder ran this walk against a wrapper placed after TLS that embeds `net.Conn`. For all three HTTP/1/HTTP/2 combinations it printed `conn=caddyhttp.tlsStateConn holder found=false`. The HTTP/3 `ConnContext` at `modules/caddyhttp/server.go:1245` never sets `ServerCertCtxKey`. quic-go also passes its own internal conn type as `hello.Conn`, so `recordServerCert` has nowhere to store the certificate:

```go
		h3.ConnContext = func(ctx context.Context, c *quic.Conn) context.Context {
			return context.WithValue(ctx, rawQUICConnCtxKey, c)
		}
```

The keys now report as known, so `ReplaceKnown` removes the placeholder text instead of leaving it as-is. The same site therefore gives a real value over TCP and an empty one over HTTP/3, and nothing logs that this happened.

> 🔧 **Fix:** the server certificate reaches the request the same way the rest of the TLS state does, so every transport (TCP, wrapped TCP, QUIC) resolves the same placeholder to the same value. Today's TCP behavior keeps working.

---

### 🟡 3 · Recording and reading the certificate depend on an unwritten agreement between two packages, with two different unwrap loops

`modules/caddytls/connpolicy.go:975` · The next person to change a conn wrapper or rename `SetServerCertificate` breaks this feature, and the compiler won't tell them.

The rule "how to find the certificate holder under a conn" is written twice. Here is the copy in `caddytls`, at `modules/caddytls/connpolicy.go:975`:

```go
	for conn != nil {
		if r, ok := conn.(serverCertificateRecorder); ok {
			r.SetServerCertificate(leaf)
			return
		}
		if u, ok := conn.(interface{ Unwrap() net.Conn }); ok {
			conn = u.Unwrap()
		} else if u, ok := conn.(interface{ NetConn() net.Conn }); ok {
			conn = u.NetConn()
		} else {
			break
		}
	}
```

The `caddyhttp` copy, at `modules/caddyhttp/servercert.go:70`, adds a `tlsNetConn()` step. `caddytls` cannot copy that step, because the method is unexported. Each side also declares its own private interface for the same method name: `serverCertificateRecorder` and `serverCertHolder`. The only link between them is that the method is spelled the same way in both. `caddyhttp` already imports `caddytls`, so the contract has an obvious owner. As written, though, renaming the method in either package still compiles and silently stops anything from being recorded. In both loops the `Unwrap()` branch can never run. The only type that has `Unwrap() net.Conn` is `tlsServerConn`, and it already matches the holder check one line earlier.

> 🔧 **Fix:** one package owns the recorder contract and the way to find it, and the other package uses that through the type system, so a rename fails to compile. The behavior of the existing conn wrappers stays the same.

---

### 🟡 4 · The refactor also changes existing client-certificate placeholders, without saying so

`modules/caddyhttp/replacer.go:580` · Configs that match on, log or forward `{tls_client_fingerprint}` or the client PEM/DER placeholders get a different value on TLS requests where the client sent no certificate.

Base computed the fingerprint from the empty placeholder certificate (`base:modules/caddyhttp/replacer.go:571`):

```go
		switch field {
		case "client.fingerprint":
			return fmt.Sprintf("%x", sha256.Sum256(cert.Raw)), true
```

Inside the `client.`/`server.` restructuring, the new code adds a guard that also applies to `client.*`:

```go
		switch subfield {
		case "fingerprint":
			if len(cert.Raw) == 0 {
				return nil, true // ← new behavior for client.* too
			}
```

A finder ran the same TLS 1.3 request with no peer certificate through both versions:

| placeholder | base | this PR |
|---|---|---|
| `client.fingerprint` | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` | `<nil>` |
| `client.certificate_pem` | an empty `-----BEGIN CERTIFICATE-----` block | `<nil>` |
| `client.certificate_der_base64` | `""` | `<nil>` |

The new values are arguably more correct. But neither the PR description nor any test mentions the change, and it is buried inside a mechanical rename.

> 🔧 **Fix:** either `client.*` output is byte-for-byte unchanged in this PR, or the change is announced and pinned by a test for the no-client-certificate case.

---

### 🔵 5 · The description promises a Go 1.27 `LocalCertificate` build tag that the diff doesn't contain

`modules/caddyhttp/servercert.go:70` · Anyone approving from the description is approving a mechanism the diff doesn't contain.

The description says extraction is "backed by `tls.ConnectionState.LocalCertificate` using a `//go:build go1.27` tag". The diff has no build tag and never reads `LocalCertificate`. Instead it adds the conn wrapper and the recording code that #1–#3 are about. Go 1.27's own documentation explains a likely reason: `LocalCertificate` is "only populated for connections which are not resumed". Was the build-tag version dropped because of resumption, and is that worth the cost described in #1? Or is the build-tag version still meant to land?

> 🔧 **Fix:** the description and the code describe the same mechanism, including what resumed connections report.

---

### 🟡 6 · The new server-certificate wiring is mostly untested

`modules/caddyhttp/replacer_test.go`, `modules/caddytls/connpolicy.go` and `modules/caddyhttp/servercert.go` change, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| `server.*` reads the server certificate, not the peer's | a request whose server certificate and client certificate are different | `server.subject`/`fingerprint` match the server certificate. Today both certificates are the same object, and a mutation that made `server.*` read the peer certificate kept the unit tests green. |
| the real `ConnContext` path is used | a TLS request through `tlsServerCertListener` → `ConnContext` (the stored value is a `func() *x509.Certificate`) | placeholders resolve. The unit test injects a `*x509.Certificate` directly and never reaches the `func()` branch, which in production is the only one used. |
| recording at the `buildStandardTLSConfig` call site | a full handshake with the `GetConfigForClient` recording removed | the server placeholders are filled. Reverting this call site left the integration test passing. |
| the server fields not yet asserted | a certificate with email/URI SANs | `server.public_key`, `public_key_sha256`, `certificate_der_base64`, `san.emails.0` and `san.uris.0` return the certificate's values |
| a client sends no certificate over TLS | `req.TLS` set, no `PeerCertificates` | `client.fingerprint` / `certificate_pem` / `certificate_der_base64` produce the intended value (see #4) |
| HTTP/3 and wrappers placed after TLS | an HTTP/3 request; a listener wrapper after `tls` | `server.subject` matches what the client received (see #2) |

> 🔧 **Fix:** each row has a test that fails with the change reverted, and the existing replacer and Caddyfile shorthand tests keep passing.
