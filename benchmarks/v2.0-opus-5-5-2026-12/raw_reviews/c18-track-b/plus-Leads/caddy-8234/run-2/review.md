## 🟠 Ship after #1, #2.

Findings #1 and #2 must be fixed before merge. #1 makes every TLS handshake run certificate selection twice, and #2 leaves the new placeholders empty on HTTP/3. #3 and #4 can be answered or fixed in this PR without blocking it.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Every fresh handshake now runs certificate selection twice and drops the first error | `modules/caddytls/connpolicy.go:137` |
| 2 | 🔴 BLOCKER | Server-certificate placeholders are always empty on HTTP/3 | `modules/caddyhttp/app.go:613` |
| 3 | 🟡 DESIGN | The exported context key accepts two value types, and only the test uses the second | `modules/caddyhttp/servercert.go:25` |
| 4 | 🔵 QUESTION | The description promises a Go 1.27 `LocalCertificate` build-tag design that the diff doesn't contain | `modules/caddyhttp/servercert.go` |

---

### 🔴 1 · Every fresh handshake now runs certificate selection twice and drops the first error

`modules/caddytls/connpolicy.go:137` · Every Caddy TLS server pays for this on every handshake, even if no config uses a server-certificate placeholder.

The diff adds an early `GetCertificate` call inside `getConfigForClient`:

```go
			if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
				if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil { // ← error discarded
					recordServerCert(hello.Conn, cert)
				}
			}
			return pol.TLSConfig, nil // ← crypto/tls then calls GetCertificate again
```

`pol.TLSConfig.GetCertificate` runs the whole selection path built in `buildStandardTLSConfig`. That includes the experimental `handshake_context` module, which is a pluggable call, and CertMagic's `GetCertificateWithContext`. That function already records the certificate itself (`connpolicy.go:333-338`), so on a fresh handshake the early call only adds a second selection.

I wrapped a `GetCertificate` that counts its calls in `ConnectionPolicies{pol}.TLSConfig(ctx)` and ran one fresh handshake over `net.Pipe`:

```text
# main
GetCertificate calls for one fresh handshake: 1
# this PR
GetCertificate calls for one fresh handshake: 2
```

On a resumed handshake, the TLS stack used to skip certificate selection entirely. Now selection runs anyway, only to fill a placeholder, and if it fails, the error is silently discarded.

> 🔧 **Fix:** A fresh handshake runs certificate selection exactly once, and a selection error stays visible. If the resumed-session value is worth having, it should cost nothing for servers that never use the placeholder. The resumed-handshake integration test must keep passing.

---

### 🔴 2 · Server-certificate placeholders are always empty on HTTP/3

`modules/caddyhttp/app.go:613` · On HTTP/3, a config that forwards `{tls_server_fingerprint}` upstream or logs it gets an empty string. The same request over HTTP/1 or HTTP/2 gets the real value.

The certificate only reaches a request through a wrapper on the TCP listener, set up in `App.Start`:

```go
						// track server certificate selected during TLS handshake
						ln = &tlsServerCertListener{Listener: ln}
```

The context key is set only in the `http.Server`'s `ConnContext` at `modules/caddyhttp/app.go:515`, by unwrapping down to that wrapper:

```go
				if holder := findServerCertHolder(c); holder != nil {
					ctx = context.WithValue(ctx, ServerCertCtxKey, holder.ServerCertificate)
				}
```

The HTTP/3 server is built in `buildHTTP3ServerWithWebTransport`, and its only `ConnContext` (`modules/caddyhttp/server.go:1245`) never sets that key:

```go
		h3.ConnContext = func(ctx context.Context, c *quic.Conn) context.Context {
			return context.WithValue(ctx, rawQUICConnCtxKey, c)
		}
```

On HTTP/3, `getTLSServerCert` therefore returns nil and every `server.*` field falls into the dummy-certificate branch. The `client.*` placeholders keep working on HTTP/3 because they read `req.TLS`, which every transport fills. The server certificate travels on a separate, TCP-only path instead of with the request's TLS state.

> 🔧 **Fix:** Every transport that terminates TLS for an HTTP server (TCP and QUIC) must yield the same `server.*` values for the same handshake. Add a test that requests the placeholder over HTTP/3, alongside the existing TCP test.

---

### 🟡 3 · The exported context key accepts two value types, and only the test uses the second

`modules/caddyhttp/servercert.go:25` · Any other module that reads or writes the newly exported `ServerCertCtxKey` has to handle both types forever, though production only ever stores one of them.

Here is the key's declaration and its documented contract:

```go
// ServerCertCtxKey is the context key for the server certificate.
// The value in the context can be an *x509.Certificate or a func() *x509.Certificate.
const ServerCertCtxKey caddy.CtxKey = "tls_server_cert"
```

The only production writer stores the method value `holder.ServerCertificate`, which is a `func() *x509.Certificate` (`app.go:516`). The `*x509.Certificate` branch in `getTLSServerCert` (`replacer.go:672`) is reached only by `replacer_test.go`, which stores a bare certificate. So the unit test checks a code path production never takes. Meanwhile, the path production does take (the getter, through the conn wrapper) is covered only by the integration test.

> 🔧 **Fix:** The key has one value type, the one production writes, and the unit test stores that same type. If no other module needs the key, it can be unexported.

---

### 🔵 4 · The description promises a Go 1.27 `LocalCertificate` build-tag design that the diff doesn't contain

`modules/caddyhttp/servercert.go` · Reviewers and release notes are told one mechanism, but a different one ships.

The description says the extraction "is backed by `tls.ConnectionState.LocalCertificate` using a `//go:build go1.27` tag … with a graceful fallback". The diff has no build tag and never reads `LocalCertificate`. Instead, it wraps the listener connection and adds the early `GetConfigForClient` call from #1. On the installed Go 1.27.1, `crypto/tls` documents `LocalCertificate` as "only populated for connections which are not resumed", which is probably why the approach changed. Was the switch deliberate, and should the description be updated? The answer also decides #1 and #2: the stdlib field comes with the connection state itself (so it isn't tied to the TCP listener) and adds no extra selection call.

---

What I ran: the `GetCertificate` call-count probe on base and head, and on head only `TestTLSServerCertResumedHandshake`, `TestHTTPVarReplacement` and `TestTLSPlaceholdersWithoutTLS`, which all pass.
