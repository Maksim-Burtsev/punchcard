## 🟠 Ship after #1.

Fix #1 before merge: every TLS handshake now looks up its certificate twice, and resumed handshakes have gone from zero lookups to one. #2 and #3 are design costs that can be fixed in this PR or a follow-up, and #4 needs an answer from the author.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Every handshake now runs certificate selection twice, and resumed handshakes run it again | `modules/caddytls/connpolicy.go:137` |
| 2 | 🟡 DESIGN | The new `server.*` placeholders are always empty over HTTP/3 | `modules/caddyhttp/app.go:613` |
| 3 | 🟡 DESIGN | The conn-unwrapping contract is copied into two packages under two interface names | `modules/caddyhttp/servercert.go:70` |
| 4 | 🔵 QUESTION | The description promises a `LocalCertificate`/go1.27 mechanism the diff does not contain | `modules/caddyhttp/servercert.go:27` |

---

### 🔴 1 · Every handshake now runs certificate selection twice, and resumed handshakes run it again

`modules/caddytls/connpolicy.go:137` · Every TLS connection, including those of non-HTTP apps that use connection policies, now pays for a second CertMagic certificate lookup. With on-demand TLS, that can mean a second `ask` request or external-manager call on the handshake path.

The diff adds an eager call to the policy's `GetCertificate` inside `getConfigForClient` at `modules/caddytls/connpolicy.go:137`, and throws away its error:

```go
			if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
				if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil { // ← first selection, error dropped
					recordServerCert(hello.Conn, cert)
				}
			}
			return pol.TLSConfig, nil // ← crypto/tls then calls GetCertificate again on a full handshake
```

That `GetCertificate` is CertMagic's full path. Its first step emits the `tls_get_certificate` event at `certmagic@v0.25.6/handshake.go:56`, and an event handler can abort the handshake there. On a cache miss, the path runs the on-demand decision function and the external certificate managers (`handshake.go:352`, `:364`). I counted calls in a real loopback handshake through `ConnectionPolicies.TLSConfig` on both trees, with a client session cache so the second handshake resumes:

```text
# main
handshake 0: resumed=false GetCertificate calls=1
handshake 1: resumed=true GetCertificate calls=0
# this PR
handshake 0: resumed=false GetCertificate calls=2
handshake 1: resumed=true GetCertificate calls=1
```

Every full handshake now runs the event handlers, the `ask` endpoint or the external managers twice, and every resumed handshake runs them once where it used to skip them. A failure from the first call is silently dropped. On a resumed connection, the placeholder also reports whichever certificate would be chosen now, not the one that authenticated the session; after a renewal the two differ.

> 🔧 **Fix:** Each handshake should select a certificate at most once, and resumed handshakes should not call the certificate manager. Record the server certificate from the selection that crypto/tls actually uses, and carry it through the session ticket if resumed connections must report it. The existing resumed-handshake integration test must keep passing, and a test should count `GetCertificate` calls per handshake.

---

### 🟡 2 · The new `server.*` placeholders are always empty over HTTP/3

`modules/caddyhttp/app.go:613` · Users who put `{http.request.tls.server.*}` in a config get the value on HTTP/1 and HTTP/2 but an empty string on HTTP/3, for the same site and the same certificate.

The diff installs the recorder only on the TCP listener, at `modules/caddyhttp/app.go:613`:

```go
					if useTLS {
						// track server certificate selected during TLS handshake
						ln = &tlsServerCertListener{Listener: ln}
```

The handshake side looks for a recorder by unwrapping `hello.Conn` in `recordServerCert` at `modules/caddytls/connpolicy.go:975`:

```go
	for conn != nil {
		if r, ok := conn.(serverCertificateRecorder); ok { // ← never true for a QUIC handshake
			r.SetServerCertificate(leaf)
			return
		}
```

For HTTP/3, quic-go sets `hello.Conn` to its own placeholder `conn` (`internal/handshake/tls_config_go126.go:30`; the go1.27 file does the same at `:22`). That object has no recorder and nothing to unwrap. The HTTP/3 server built in `modules/caddyhttp/server.go` never puts `ServerCertCtxKey` into its request context. So `getTLSServerCert` returns nil, and the placeholders fall through to the empty dummy certificate. The cause is that the value is passed through a wrapper around the TCP connection rather than kept with the handshake itself.

> 🔧 **Fix:** The server certificate should be available for every transport Caddy terminates TLS on, HTTP/3 included, or the docs at `app.go:110` should say which transports it works on. Add a test that covers an HTTP/3 request.

---

### 🟡 3 · The conn-unwrapping contract is copied into two packages under two interface names

`modules/caddyhttp/servercert.go:70` · The two packages now share an unwritten agreement on a method name and on the unwrap order. If either side changes alone, it compiles and stops recording without any error.

The reading side lives in `findServerCertHolder` at `modules/caddyhttp/servercert.go:70`:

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
```

The writing side is a second copy in `recordServerCert` at `modules/caddytls/connpolicy.go:975`. It uses its own `serverCertificateRecorder` interface (`connpolicy.go:955`), and its unwrap list differs because it lacks `tlsNetConn`:

```go
	for conn != nil {
		if r, ok := conn.(serverCertificateRecorder); ok {
			r.SetServerCertificate(leaf)
			return
		}
		if u, ok := conn.(interface{ Unwrap() net.Conn }); ok {
			conn = u.Unwrap()
		} else if u, ok := conn.(interface{ NetConn() net.Conn }); ok {
```

`caddyhttp` already imports `caddytls`. Yet the only thing tying the writer to the reader is that both happen to use the method name `SetServerCertificate`. Renaming it on one side would still compile and would silently stop recording. A listener wrapper added later that exposes only one of these unwrap methods would also break recording without an error.

> 🔧 **Fix:** Define the recorder contract and the unwrap walk once, in the lower package, and have both sides use it. Behavior on TLS listeners with and without listener wrappers must stay the same.

---

### 🔵 4 · The description promises a `LocalCertificate`/go1.27 mechanism the diff does not contain

`modules/caddyhttp/servercert.go:27` · Reviewers approving from the description would be approving a design that isn't in the diff.

The PR description says the server certificate is "backed by `tls.ConnectionState.LocalCertificate` using a `//go:build go1.27` tag … with a graceful fallback". The diff has no build tags. `tls.ConnectionState` on the Go 1.27.1 toolchain here has no `LocalCertificate` field. The second commit replaced that idea with the connection wrapper and the extra `GetCertificate` call behind #1 and #2. The exported key at `modules/caddyhttp/servercert.go:27` also accepts two value types, a certificate or a getter. The unit test uses one and production uses the other, so the published contract is still in flux.

```go
// ServerCertCtxKey is the context key for the server certificate.
// The value in the context can be an *x509.Certificate or a func() *x509.Certificate.
const ServerCertCtxKey caddy.CtxKey = "tls_server_cert"
```

> 🔧 **Fix:** The description should match the mechanism that ships, or the code should match the description. The exported context key should promise one value type that tests and production both use.
