## 🟠 Ship after #1.

Finding #1 must be fixed before merge. Of the rest, #2 is a real gap on HTTP/3 that should close in this PR, #3 needs an answer from the author, and #4 lists the tests that are missing.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | The resumption workaround runs certificate selection again on every handshake and still reports the wrong certificate on resumed sessions | `modules/caddytls/connpolicy.go:137` |
| 2 | 🟡 DESIGN | Server-certificate placeholders come back empty on HTTP/3 and behind post-TLS listener wrappers | `modules/caddyhttp/servercert.go:75` |
| 3 | 🔵 QUESTION | The description promises `LocalCertificate` behind a go1.27 build tag, but the diff ships a listener wrapper instead | `modules/caddyhttp/servercert.go` |
| 4 | 🟡 DESIGN | The new server placeholders and the changed client output have no test that tells them apart | `modules/caddyhttp/replacer.go` |

---

### 🔴 1 · The resumption workaround runs certificate selection again on every handshake and still reports the wrong certificate on resumed sessions

`modules/caddytls/connpolicy.go:137` · Every TLS listener using Caddy's connection policies now runs certmagic's full certificate lookup twice per handshake and throws away the first error. On a resumed session the placeholder reports whichever certificate is current now, not the one the client was actually served.

The diff adds this to `GetConfigForClient`, which crypto/tls calls before it calls `GetCertificate` itself:

```go
			if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
				if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil {   // ← error discarded
					recordServerCert(hello.Conn, cert)
				}
			}
			return pol.TLSConfig, nil
```

The policy's own `GetCertificate` already records the certificate on every full handshake, at `modules/caddytls/connpolicy.go:333`:

```go
			cert, err := cfg.GetCertificateWithContext(ctx, hello)
			if err != nil {
				return nil, err
			}
			recordServerCert(hello.Conn, cert)
```

A handshake probe on head and base, run over loopback, counted calls to the policy's `GetCertificate`:

- **Full TLS 1.3 handshake:** 1 call before this change, 2 after.
- **Resumed TLS 1.3 handshake:** 0 before, 1 after.
- **Handshakes crypto/tls then rejects** (ALPN mismatch, TLS 1.1): 0 before, 1 after.

Each extra call goes through `GetCertificateWithContext`. That means the `tls_get_certificate` event is emitted again, the on-demand `ask` permission check runs again, an on-demand issuance can be attempted twice, and its first failure is silently dropped.

A second probe rotated the certificate from A to B between two connections. The resumed connection's peer saw A, but the recorded certificate was B. The re-run cannot reproduce the certificate the session was authenticated with, which is exactly the case the new integration test claims to cover.

> 🔧 **Fix:** certificate selection runs at most once per handshake, and its failure reaches crypto/tls. On a resumed connection, `{http.request.tls.server.*}` reports the certificate the session was originally served with, or reports nothing, but never a freshly selected one. Full-handshake placeholders keep working.

---

### 🟡 2 · Server-certificate placeholders come back empty on HTTP/3 and behind post-TLS listener wrappers

`modules/caddyhttp/servercert.go:75` · On HTTP/3 (enabled by Caddy by default) and on h1-only or h2-only servers with a post-TLS listener wrapper, every `{tls_server_*}` value comes back as an empty string. `server.serial` shows up as the literal `<nil>` instead. Because `req.TLS` is set, nothing distinguishes this from a real value.

The new code carries the certificate from the handshake to the request by walking a chain of connection wrappers. That walk is in `findServerCertHolder`:

```go
		if u, ok := c.(interface{ tlsNetConn() net.Conn }); ok {
			c = u.tlsNetConn()
		} else if u, ok := c.(interface{ Unwrap() net.Conn }); ok {
			c = u.Unwrap()
		} else if u, ok := c.(interface{ NetConn() net.Conn }); ok {
			c = u.NetConn()
		} else {
			break   // ← the holder is never reached
		}
```

The HTTP/2 listener wraps a TLS connection in a type that exposes none of those three methods, at `modules/caddyhttp/http2listener.go:69`:

```go
		return tlsStateConn{http2StateConn{h2Conn}}, nil
```

A probe confirmed that with a post-TLS wrapper on an h1-only or h2-only server, the holder is not found and the recorded certificate is empty.

On HTTP/3, quic-go replaces `hello.Conn` with its own stand-in connection, so `recordServerCert` has nothing to write to. The h3 `ConnContext` at `modules/caddyhttp/server.go:1245` also never sets `ServerCertCtxKey`:

```go
		h3.ConnContext = func(ctx context.Context, c *quic.Conn) context.Context {
			return context.WithValue(ctx, rawQUICConnCtxKey, c)
		}
```

There is a second copy of the same walk in `modules/caddytls/connpolicy.go` (`recordServerCert`), and it lacks the `tlsNetConn` branch. The two packages also agree on the `SetServerCertificate` method name only by duck typing. The next wrapper anyone adds has two walks to update, and nothing fails if either is missed.

> 🔧 **Fix:** each transport Caddy serves either delivers the selected server certificate to the request or reports the placeholder as unavailable, rather than an empty value. The way connections are unwrapped to find the certificate should be defined once, not separately in `caddyhttp` and `caddytls`.

---

### 🔵 3 · The description promises `LocalCertificate` behind a go1.27 build tag, but the diff ships a listener wrapper instead

`modules/caddyhttp/servercert.go` · The PR says extraction is "backed by `tls.ConnectionState.LocalCertificate` using a `//go:build go1.27` tag". The diff contains no build tag and never reads `LocalCertificate`. Instead it adds a connection wrapper, a second certificate lookup, and two duck-typed interfaces.

The standard library's field already carries what the wrapper tries to rebuild by hand. Its documentation also answers the resumption question that drove #1: it is "only populated for connections which are not resumed (DidResume is false)."

Which design is intended? If it is the stdlib field, most of `servercert.go` and the `connpolicy.go` changes go away, and resumed connections become an explicit "unavailable" case. If it is the wrapper, the description should say why the stdlib field was rejected and what it costs (#1, #2).

---

### 🟡 4 · The new server placeholders and the changed client output have no test that tells them apart

`modules/caddyhttp/replacer.go`, `modules/caddyhttp/servercert.go` and `modules/caddyhttp/app.go` change, and no test covers these cases:

| Case | Input | Expected |
|---|---|---|
| server and client certificates are different | `TestHTTPVarReplacement` puts the same `cert` in both `ServerCertCtxKey` and `PeerCertificates[0]` | `server.subject` and `client.subject` each return their own certificate's subject |
| client placeholders over TLS with no client certificate | `req.TLS` set, no peer certs, `{http.request.tls.client.fingerprint}` and `…client.certificate_pem` | the new output is pinned. A probe showed it changed in this diff from `e3b0c442…` and an empty PEM block to `""` |
| HTTP/3 request | `{tls_server_subject}` served over h3 | the real subject, or an explicit "unavailable" (see #2) |
| post-TLS listener wrapper, h1 only | `listener_wrappers` with a wrapper after `tls`, `protocols h1`, `{tls_server_subject}` | the real subject |
| the getter value stored in the connection context | `ServerCertCtxKey` holding a `func() *x509.Certificate` | the unit test resolves the getter's certificate; today only the integration test reaches this branch |
| server `public_key`, `public_key_sha256` and `certificate_der_base64` | a server certificate in the context | each matches a literal computed independently of the code under test |

> 🔧 **Fix:** each row has a test that goes red with the change reverted, and the existing client-placeholder tests keep passing.
