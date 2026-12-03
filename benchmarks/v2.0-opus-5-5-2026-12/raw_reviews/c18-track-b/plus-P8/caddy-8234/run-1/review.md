## 🟠 Ship after #1.

Finding #1 must be fixed before merge, because it doubles certificate selection on every TLS handshake for every site. #2 through #5 can be fixed in this PR or filed.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Every TLS handshake now runs certificate selection twice, whether or not any route uses the new placeholders | `modules/caddytls/connpolicy.go:137` |
| 2 | 🟡 DESIGN | Server-certificate placeholders are always empty on HTTP/3 | `modules/caddyhttp/app.go:515` |
| 3 | 🟡 DESIGN | caddytls and caddyhttp share one connection-wrapper contract by method name, with two unwrap loops that already differ | `modules/caddytls/connpolicy.go:955` |
| 4 | 🔵 QUESTION | The description describes a mechanism that is not in the diff | `modules/caddyhttp/servercert.go:25` |
| 5 | 🟡 DESIGN | The server-certificate paths have no test that tells server from client or counts selections | `modules/caddyhttp/replacer_test.go` |

---

### 🔴 1 · Every TLS handshake now runs certificate selection twice, whether or not any route uses the new placeholders

`modules/caddytls/connpolicy.go:137` · Every Caddy server terminating TLS pays for a second certificate lookup on every full handshake. Every `tls_get_certificate` event handler and every `handshake_context` module now runs twice per connection.

The diff adds a call to the policy's `GetCertificate` inside `GetConfigForClient`. That callback runs before crypto/tls makes its own `GetCertificate` call:

```go
			if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
				if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil { // ← full selection #1, error discarded
					recordServerCert(hello.Conn, cert)
				}
			}
			return pol.TLSConfig, nil // ← crypto/tls then calls GetCertificate again: selection #2
```

That `GetCertificate` is the closure from `buildStandardTLSConfig`. It runs the handshake-context module and certmagic's `GetCertificateWithContext`, which emits an event on each call (`certmagic@v0.25.6/handshake.go:56`):

```go
	if cfg.shouldEmit("tls_get_certificate") {
		if err := cfg.emit(ctx, "tls_get_certificate", map[string]any{"client_hello": clientHelloWithoutConn(clientHello)}); err != nil {
```

I counted `GetCertificate` calls for one full handshake through `ConnectionPolicies.TLSConfig`. The count was 1 on the base commit and 2 on this PR. The extra call exists so that resumed handshakes can record a certificate. On resumption, though, it records whatever selection returns *now*, not the certificate the session was originally authenticated with. After a certificate renewal, the placeholder can name a certificate the client never received.

> 🔧 **Fix:** Selection must run at most once per handshake, and a resumed connection must either report the certificate it was originally authenticated with or report none. A full handshake must still populate the placeholders, as the new integration test expects.

---

### 🟡 2 · Server-certificate placeholders are always empty on HTTP/3

`modules/caddyhttp/app.go:515` · Caddy enables h3 by default, so a client that upgrades through Alt-Svc gets empty `{http.request.tls.server.*}` values. The docs table makes no exception for HTTP/3.

The context value is set only in the TCP `http.Server`'s `ConnContext`. It is set only when the connection unwraps to the new `tlsServerConn`:

```go
				if holder := findServerCertHolder(c); holder != nil {
					ctx = context.WithValue(ctx, ServerCertCtxKey, holder.ServerCertificate)
				}
```

On QUIC, quic-go hands crypto/tls its own connection type as `hello.Conn` (`quic-go@v0.63.0/internal/handshake/tls_config_go127.go:22`). That means `recordServerCert` has nothing to record onto:

```go
		ClientHelloInfoConn: &conn{localAddr: localAddr, remoteAddr: remoteAddr},
```

The h3 `ConnContext` at `modules/caddyhttp/server.go:1245` never sets `ServerCertCtxKey`, so `getTLSServerCert` returns nil for every HTTP/3 request.

> 🔧 **Fix:** The server-certificate placeholders must return the same value over h1, h2 and h3 on the same site, or the documentation must state that h3 is excluded. The h1/h2 behavior must keep working.

---

### 🟡 3 · caddytls and caddyhttp share one connection-wrapper contract by method name, with two unwrap loops that already differ

`modules/caddytls/connpolicy.go:955` · If either package renames `SetServerCertificate`, or adds a wrapper that only one loop can see through, the placeholders go silently empty with no compile error and no log.

caddytls declares its own interface and its own unwrap walk (lines 955 and 975):

```go
type serverCertificateRecorder interface {
	SetServerCertificate(*x509.Certificate)
}
...
	for conn != nil {
		if r, ok := conn.(serverCertificateRecorder); ok {
			r.SetServerCertificate(leaf)
			return
		}
		if u, ok := conn.(interface{ Unwrap() net.Conn }); ok {
```

caddyhttp declares a second interface with the same method, plus a second walk that also follows `tlsNetConn()`, which the caddytls walk does not (`modules/caddyhttp/servercert.go:70`):

```go
func findServerCertHolder(c net.Conn) serverCertHolder {
	for c != nil {
		if h, ok := c.(serverCertHolder); ok {
			return h
		}
```

What links the two packages is an agreement on meaning and an algorithm copied on both sides, not a type either side imports. These two copies already differ, so they will drift further apart.

> 🔧 **Fix:** Define the recorder contract and the way to reach it from a connection in one place that both packages use. All existing listener-wrapper orderings must keep resolving the holder.

---

### 🔵 4 · The description describes a mechanism that is not in the diff

`modules/caddyhttp/servercert.go:25` · Anyone approving from the description will expect a `//go:build go1.27` path backed by `tls.ConnectionState.LocalCertificate`. The code has no build tag and never reads `LocalCertificate`.

The diff instead adds a connection wrapper and a context key:

```go
// ServerCertCtxKey is the context key for the server certificate.
// The value in the context can be an *x509.Certificate or a func() *x509.Certificate.
const ServerCertCtxKey caddy.CtxKey = "tls_server_cert"
```

The local toolchain is go1.27.1, and its `ConnectionState.LocalCertificate` is documented as "only populated for connections which are not resumed". That probably explains why the second commit dropped it. If so, the resumption workaround is what causes finding #1, and that trade-off should be stated in the description so reviewers can judge it.

> 🔧 **Fix:** The description must match the mechanism that ships and say why `LocalCertificate` was dropped. Otherwise, the code should return to the described design.

---

### 🟡 5 · The server-certificate paths have no test that tells server from client or counts selections

`modules/caddyhttp/replacer.go`, `modules/caddytls/connpolicy.go` and `modules/caddyhttp/app.go` change, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| Server and client certificates differ | `ServerCertCtxKey` set to a certificate other than the peer certificate (the unit test reuses the client certificate, so `server.subject` expects `CN=client.localdomain`) | `server.*` returns the server certificate's fields and `client.*` returns the peer's |
| Selection runs once per handshake | One full handshake through `ConnectionPolicies.TLSConfig` with a counting `GetCertificate` | Exactly one call |
| Resumption after certificate rotation | Full handshake, swap the cached certificate for the same name, then resume | The placeholder reports the certificate actually presented to the client, or nothing |
| HTTP/3 request | GET over h3 to a site using `{http.request.tls.server.subject}` | Same value as over h2 |
| Policy with `drop` or no matching policy | ClientHello that hits `pol.Drop` | Connection refused, no certificate recorded |

> 🔧 **Fix:** Each row needs a test that fails when the corresponding behavior regresses. The existing client-certificate placeholder tests must keep passing.
