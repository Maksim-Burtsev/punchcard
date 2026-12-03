## 🟠 Ship after #1, #2.

Findings #1 and #2 must be fixed before merge. Over HTTP/3 the new placeholders come back empty, and every TLS handshake now looks up its certificate twice whether or not anyone uses the placeholders. #3 and #4 can follow, and #5 lists the tests that are missing.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | `server.*` placeholders are empty on every HTTP/3 request | `modules/caddyhttp/app.go:507` |
| 2 | 🔴 BLOCKER | Every full TLS handshake now runs certificate selection twice | `modules/caddytls/connpolicy.go:137` |
| 3 | 🟡 DESIGN | The two packages share a contract only by matching a method name, and the conn-unwrapping walk is written twice | `modules/caddytls/connpolicy.go:955` |
| 4 | 🔵 QUESTION | The description explains a mechanism the diff no longer contains | `modules/caddytls/connpolicy.go` |
| 5 | 🟡 DESIGN | The placeholder rework has untested cases | `modules/caddyhttp/replacer.go` |

---

### 🔴 1 · `server.*` placeholders are empty on every HTTP/3 request

`modules/caddyhttp/app.go:507` · Any site using `{tls_server_*}` gets the right value on the first HTTP/1 or HTTP/2 request and an empty string once the browser follows Alt-Svc to HTTP/3, which Caddy enables by default.

The certificate reaches a request only through the TCP `http.Server`'s `ConnContext`, which looks for the `tlsServerConn` that wraps the TCP listener:

```go
ConnContext: func(ctx context.Context, c net.Conn) context.Context {
	...
	if holder := findServerCertHolder(c); holder != nil {
		ctx = context.WithValue(ctx, ServerCertCtxKey, holder.ServerCertificate)
	}
```

HTTP/3 handshakes go through the same `GetCertificate`, so `recordServerCert` does run. But the `hello.Conn` that quic-go passes is its own stand-in connection, not a `tlsServerConn`. Here is `internal/handshake/tls_config_go127.go:22` in quic-go v0.63.0:

```go
ClientHelloInfoConn: &conn{localAddr: localAddr, remoteAddr: remoteAddr},
```

The recorder finds nobody to write to, and `buildHTTP3ServerWithWebTransport` (`modules/caddyhttp/server.go:1228`) never sets `ServerCertCtxKey`. `getTLSReplacement` then falls back to the dummy `new(x509.Certificate)`, and every `server.*` field renders empty. The empty value looks the same as a legitimately absent certificate. The cause is the design: the selected certificate is stored on a TCP-only connection wrapper rather than somewhere both transports share.

> 🔧 **Fix:** every transport Caddy serves TLS on (TCP and QUIC) exposes the selected server certificate to the request. An HTTP/3 request reports the same `server.subject` as an HTTP/2 request to the same site, and resumed TCP handshakes keep working.

---

### 🔴 2 · Every full TLS handshake now runs certificate selection twice

`modules/caddytls/connpolicy.go:137` · Every Caddy server pays for this, including ones that never use the placeholders. The certificate lookup runs twice per handshake, and so do the `tls_get_certificate` event, the `handshake_context` module and, for names not in the cache, the external certificate managers and the on-demand permission check. The first call's error is thrown away.

The diff adds a certificate lookup inside `GetConfigForClient` and discards its error:

```go
if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
	if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil { // ← full certmagic lookup, error dropped
		recordServerCert(hello.Conn, cert)
	}
}
return pol.TLSConfig, nil                                            // ← crypto/tls then calls GetCertificate again
```

The `GetCertificate` it calls is the policy's own closure, which records again at `modules/caddytls/connpolicy.go:333`:

```go
cert, err := cfg.GetCertificateWithContext(ctx, hello)
if err != nil {
	return nil, err
}
recordServerCert(hello.Conn, cert)
```

I ran a probe test in `modules/caddytls`. It built `ConnectionPolicies{{TLSConfig: inner}}`, where `inner.GetCertificate` counts its calls, then completed real TLS handshakes against `cp.TLSConfig(ctx)`:

```
# main (bfdbeb4)
probe_getcert_test.go:51: handshake 0 resumed=false GetCertificate calls=1
# this PR (92b7a6f)
probe_getcert_test.go:51: handshake 0 resumed=false GetCertificate calls=2
```

Inside certmagic, `GetCertificateWithContext` emits `tls_get_certificate`, which Caddy forwards to its events app (`modules/caddytls/tls.go:260`), so subscribers now fire twice per handshake. For a name not in the in-memory cache, it also calls `getCertFromAnyCertManager` and `checkIfCertShouldBeObtained` (`handshake.go:352`, `:364`). The extra call exists so that resumed handshakes, where crypto/tls skips `GetCertificate`, still get a recorded certificate. The integration test depends on that. But it charges the whole fleet for a feature most configs don't use. On a resumed session it can also report whichever certificate is current now rather than the one the session was established with.

> 🔧 **Fix:** a full handshake runs certificate selection exactly once, and no lookup error is silently dropped. The resumed-handshake case in `TestTLSServerCertResumedHandshake` keeps reporting the certificate.

---

### 🟡 3 · The two packages share a contract only by matching a method name, and the conn-unwrapping walk is written twice

`modules/caddytls/connpolicy.go:955` · Rename `SetServerCertificate` in one package, or add a connection wrapper that only one of the two walks can see through, and the placeholders go empty with no compile error and no failing unit test.

caddytls declares its own copy of the interface, then a walk through the connection layers:

```go
type serverCertificateRecorder interface {
	SetServerCertificate(*x509.Certificate)
}
```

caddyhttp declares a second interface, `serverCertHolder`, with the same method. It walks the layers again at `modules/caddyhttp/servercert.go:70`, and this copy also knows about `tlsNetConn`, which the caddytls copy doesn't:

```go
func findServerCertHolder(c net.Conn) serverCertHolder {
	for c != nil {
		if h, ok := c.(serverCertHolder); ok {
			return h
		}
		if u, ok := c.(interface{ tlsNetConn() net.Conn }); ok {
			c = u.tlsNetConn()
		} else if u, ok := c.(interface{ Unwrap() net.Conn }); ok {
```

The exported `ServerCertCtxKey` also accepts two value types (`*x509.Certificate` or `func() *x509.Certificate`, `modules/caddyhttp/replacer.go:672`). Production code only stores the func; the unit test only stores the pointer. Three agreements now hold across a package boundary by convention alone.

> 🔧 **Fix:** the record-and-retrieve contract has one owner and one declared type that both packages compile against, and the context value has a single type. Existing client-certificate placeholders keep working unchanged.

---

### 🔵 4 · The description explains a mechanism the diff no longer contains

`modules/caddytls/connpolicy.go` · Anyone approving from the description will miss that this change now edits the TLS handshake path of every Caddy server.

The description says extraction is "backed by `tls.ConnectionState.LocalCertificate` using a `//go:build go1.27` tag". Commit `92b7a6f` deleted `replacer_tls_server_go127.go` and `replacer_tls_server_compat.go`. In their place it added a listener wrapper in caddyhttp, a recorder hook inside both caddytls certificate callbacks, and an integration test. The reason is plausible: Go 1.27's `LocalCertificate` is documented as "only populated for connections which are not resumed". But the description doesn't say so, and it doesn't mention the caddytls change at all. Was the switch deliberate? If so, the description should describe the current design and explain why it must sit in the handshake path (see #2).

---

### 🟡 5 · The placeholder rework has untested cases

`modules/caddyhttp/replacer.go` changes, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| client-cert fields on a TLS request with no client certificate | `{http.request.tls.client.fingerprint}` and `{http.request.tls.client.certificate_pem}` over TLS, no client cert | Decide the intended value and pin it. Before this change the dummy certificate gave the SHA-256 of empty input and an empty PEM block. The new `len(cert.Raw) == 0` guards now return empty. |
| server public key fields | `{http.request.tls.server.public_key}` / `..._sha256` with a server certificate in context | The hex-encoded key and its SHA-256 |
| the production context value shape | A request whose context holds the `func() *x509.Certificate` getter (what `ConnContext` stores), not a bare `*x509.Certificate` | `server.subject` resolves through the getter |

> 🔧 **Fix:** each row has a test that goes red if the change is reverted. The existing client-certificate placeholder tests keep passing.
