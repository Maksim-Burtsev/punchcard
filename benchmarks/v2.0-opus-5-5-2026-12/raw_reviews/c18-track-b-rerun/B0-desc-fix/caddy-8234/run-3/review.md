## 🟠 Ship after #1, #2.

Findings #1 and #2 must be fixed before merge. #1 adds a second certificate lookup to every TLS handshake Caddy serves, and #2 makes the new placeholders always empty over HTTP/3. #3–#6 can follow.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Every handshake now runs certificate selection twice, including on-demand `ask` and the `handshake_context` hook | `modules/caddytls/connpolicy.go:137` |
| 2 | 🔴 BLOCKER | Server-certificate placeholders are always empty on HTTP/3 | `modules/caddyhttp/app.go:515` |
| 3 | 🟡 DESIGN | caddytls and caddyhttp share an unwritten duck-typed contract, with two diverging unwrap walkers | `modules/caddytls/connpolicy.go:955` |
| 4 | 🔵 QUESTION | The description describes a mechanism the diff does not contain | `modules/caddyhttp/servercert.go:29` |
| 5 | 🔵 QUESTION | Existing client-cert placeholders change output when no client cert is presented | `modules/caddyhttp/replacer.go:581` |
| 6 | 🟡 DESIGN | The client-placeholder output change has no test | `modules/caddyhttp/replacer.go` |

---

### 🔴 1 · Every handshake now runs certificate selection twice, including on-demand `ask` and the `handshake_context` hook

`modules/caddytls/connpolicy.go:137` · Every Caddy TLS user now pays for a second certificate lookup per handshake, whether or not they use these placeholders, and any side effects inside that lookup run twice.

The diff adds a lookup inside `getConfigForClient`. The result is used only for recording, and its error is thrown away:

```go
			if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
				if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil { // ← full certmagic lookup; error discarded
					recordServerCert(hello.Conn, cert)
				}
			}
			return pol.TLSConfig, nil
```

On a full handshake, crypto/tls then calls the same `GetCertificate` again. That function already records the certificate (`connpolicy.go:337`) after running the `handshake_context` module and `GetCertificateWithContext`. For a name that is not in the cache, certmagic runs the on-demand `DecisionFunc` (Caddy's `ask` HTTP endpoint) on each call. So every SNI that is refused now costs two `ask` requests, and on-demand issuance or the storage load starts inside `GetConfigForClient`. Resumed handshakes never called `GetCertificate` before; now each one does a lookup. That lookup returns whatever selection would pick right now, so after a renewal the placeholder shows a certificate the client never received.

A probe that counts calls to a policy's `GetCertificate` over one full `tls.Server` handshake:

```
# main
GetCertificate calls for one full handshake: 1
# this PR
GetCertificate calls for one full handshake: 2
```

> 🔧 **Fix:** run certificate selection, with its on-demand and handshake-context side effects, exactly once per full handshake. Resumed handshakes must not start a new selection, and the existing resumed-handshake placeholder test must keep passing.

---

### 🔴 2 · Server-certificate placeholders are always empty on HTTP/3

`modules/caddyhttp/app.go:515` · A client that switches to HTTP/3 through Alt-Svc gets empty `{http.request.tls.server.*}` values. HTTP/3 is on by default, and the same request over HTTP/1.1 or HTTP/2 gets the real values.

The certificate reaches the request only through the `net/http` `ConnContext` hook:

```go
				if holder := findServerCertHolder(c); holder != nil {
					ctx = context.WithValue(ctx, ServerCertCtxKey, holder.ServerCertificate)
				}
```

The HTTP/3 server is built in `buildHTTP3ServerWithWebTransport` (`modules/caddyhttp/server.go:1228`) and never sets `ServerCertCtxKey`. Its handshake also cannot record anything: quic-go hands crypto/tls a fake connection (`quic-go@v0.63.0/internal/handshake/tls_config_go127.go:22`):

```go
		ClientHelloInfoConn: &conn{localAddr: localAddr, remoteAddr: remoteAddr},
```

So `recordServerCert` finds no `SetServerCertificate` on `hello.Conn`, and `getTLSServerCert` returns nil for every HTTP/3 request. The fields are documented in `app.go` with no note about protocols.

> 🔧 **Fix:** server-certificate placeholders resolve to the same values over HTTP/3 as over HTTP/1.1 and HTTP/2, a test covers an HTTP/3 request, and plain-HTTP requests still leave the placeholders unset.

---

### 🟡 3 · caddytls and caddyhttp share an unwritten duck-typed contract, with two diverging unwrap walkers

`modules/caddytls/connpolicy.go:955` · The feature turns off silently, with no compile error, if either side renames the method or adds a connection wrapper that only one walker can see through.

The writer in caddytls declares its own interface and walks `Unwrap`/`NetConn`:

```go
type serverCertificateRecorder interface {
	SetServerCertificate(*x509.Certificate)
}
```

The reader in caddyhttp declares a second interface over the same method (`modules/caddyhttp/servercert.go:29`). Its walker (`servercert.go:70`) also follows `tlsNetConn`, which the caddytls walker does not:

```go
type serverCertHolder interface {
	SetServerCertificate(*x509.Certificate)
	ServerCertificate() *x509.Certificate
}
```

The two walkers already disagree on which wrappers they look through. Nothing ties the two interfaces together except the string `SetServerCertificate`. The exported `ServerCertCtxKey` also accepts two value types (`*x509.Certificate` or `func() *x509.Certificate`), which every future reader has to handle.

> 🔧 **Fix:** define the recording contract and the connection-unwrapping rule once, in the package that owns the TLS connection policies, and make the context value a single type. Recording and lookup over HTTP/1.1 and HTTP/2, fresh and resumed, must keep working.

---

### 🔵 4 · The description describes a mechanism the diff does not contain

`modules/caddyhttp/servercert.go:29` · Reviewers will approve a design that is not the one being merged.

The description says extraction is "backed by `tls.ConnectionState.LocalCertificate` using a `//go:build go1.27` tag" with a fallback for older toolchains. The diff has no build tag and never reads `LocalCertificate`. Instead it wraps the listener and intercepts `GetCertificate`, as shown in #1 and #3. Go 1.27 does have that field, but its doc comment (`crypto/tls/common.go:328`) says it is "only populated for connections which are not resumed". That may be why the approach changed. Was the switch deliberate, and was the trade-off weighed against #1 and #2? Please update the description to match the code either way.

> 🔧 **Fix:** the description names the mechanism actually merged and its known gaps (resumption, HTTP/3).

---

### 🔵 5 · Existing client-cert placeholders change output when no client cert is presented

`modules/caddyhttp/replacer.go:581` · Anyone who logs, forwards or matches on `{http.request.tls.client.fingerprint}` or `certificate_pem` sees a different value for TLS requests that carry no client certificate. The description does not mention this.

The new `len(cert.Raw) == 0` guards apply to the shared `client.` path too:

```go
		case "fingerprint":
			if len(cert.Raw) == 0 {
				return nil, true
			}
```

The same request (TLS, no peer certificates) run through `addHTTPVarsToReplacer` in each tree:

```
# main
client.fingerprint = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
client.certificate_pem = "-----BEGIN CERTIFICATE-----\n-----END CERTIFICATE-----\n"
# this PR
client.fingerprint = ""
client.certificate_pem = ""
```

The new output is arguably more correct. But it is a behavior change to an existing placeholder, mixed into a refactor that claims to only unify client and server handling. Is it intended, and should it go in the release notes?

> 🔧 **Fix:** either keep client output unchanged in this PR, or state the change in the description and pin it with a test.

---

### 🟡 6 · The client-placeholder output change has no test

`modules/caddyhttp/replacer.go` changes, and no test covers this case:

| Case | Input | Expected |
|---|---|---|
| client placeholders over TLS with no client certificate | `req.TLS` set, `PeerCertificates` empty | `client.fingerprint`, `client.certificate_pem` and `client.certificate_der_base64` return whatever the PR decides for #5, asserted explicitly |

> 🔧 **Fix:** a test pins the no-client-cert output of the client placeholders. The existing server and client placeholder tests in `replacer_test.go` must keep passing.
