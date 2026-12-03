## 🔴 Wrong shape. Talk before more code.

To get the selected certificate, this change wraps every TLS connection and runs certificate selection a second time. As a result, every handshake does extra certificate lookups (on-demand `ask` calls included), and HTTP/3 requests never receive the values. The PR description promises a different design: reading `tls.ConnectionState.LocalCertificate` behind a `go1.27` build tag. Settle which mechanism ships before adding more code to this one.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Every handshake now runs certificate selection twice, resumed ones once | `modules/caddytls/connpolicy.go:137` |
| 2 | 🟡 DESIGN | HTTP/3 requests never see the server certificate | `modules/caddyhttp/app.go:614` |
| 3 | 🔵 QUESTION | The description's `LocalCertificate` / `go1.27` design is not what the diff ships | `modules/caddyhttp/servercert.go:26` |
| 4 | 🟡 DESIGN | The handshake-side behavior has no test | `modules/caddytls/connpolicy.go` |

---

### 🔴 1 · Every handshake now runs certificate selection twice, resumed ones once

`modules/caddytls/connpolicy.go:137` · Operators using on-demand TLS, `get_certificate` managers or a handshake-context module pay for each certificate lookup twice per full handshake, and resumed sessions now trigger a lookup they never did before.

The diff adds a speculative call to the policy's `GetCertificate` inside `getConfigForClient`. The result is used only for recording, and its error is discarded:

```go
			if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
				if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil { // ← extra lookup, error dropped
					recordServerCert(hello.Conn, cert)
				}
			}
```

`crypto/tls` then calls the same `GetCertificate` again during a full handshake. That closure, at `modules/caddytls/connpolicy.go:333`, already records the certificate itself:

```go
			cert, err := cfg.GetCertificateWithContext(ctx, hello)
			if err != nil {
				return nil, err
			}
			recordServerCert(hello.Conn, cert)
```

On a cache miss, certmagic's `getCertDuringHandshake` asks the external managers and then `checkIfCertShouldBeObtained`, which invokes `OnDemand.DecisionFunc` (the `ask` endpoint) on every call. For an unknown SNI name, the `ask` endpoint and any `get_certificate` backend are now called twice per handshake. I counted calls to a policy's `GetCertificate` across one full handshake and one resumed handshake, using the same probe test on the base commit and on this PR:

```
== base
handshake 0 resumed=false GetCertificate calls=1
handshake 1 resumed=true GetCertificate calls=0
== this PR
handshake 0 resumed=false GetCertificate calls=2
handshake 1 resumed=true GetCertificate calls=1
```

On a resumed handshake, the recorded value is whatever certificate selection picks now, not the certificate the session was actually established with. After a renewal or a policy change, the placeholder reports a certificate the client never received.

> 🔧 **Fix:** Learn the presented certificate from the handshake itself (the leaf `crypto/tls` actually sent). Each handshake must run certificate selection at most once, as on main, and a resumed session must report the certificate it was established with.

---

### 🟡 2 · HTTP/3 requests never see the server certificate

`modules/caddyhttp/app.go:614` · On the same site, `{tls_server_subject}` resolves over HTTP/1.1 and HTTP/2 but is always empty over HTTP/3, which Caddy enables by default.

The diff inserts the recording wrapper only into the TCP listener stack:

```go
						ln = &tlsServerCertListener{Listener: ln}
```

The holder is attached to the context only in the TCP server's `ConnContext`, at `modules/caddyhttp/app.go:515`:

```go
				if holder := findServerCertHolder(c); holder != nil {
					ctx = context.WithValue(ctx, ServerCertCtxKey, holder.ServerCertificate)
				}
```

QUIC handshakes go through `tls.QUICServer`, which calls `Server(nil, …)`, so `hello.Conn` is never a `tlsServerConn`. The HTTP/3 server's own `ConnContext` (`modules/caddyhttp/server.go:1245`) stores only the raw QUIC connection. Every `http.request.tls.server.*` placeholder therefore resolves to the dummy empty-certificate value. I found this by reading the code; I did not run an HTTP/3 request. The connection state that HTTP/3 requests carry already has the certificate in Go 1.27 (`LocalCertificate`). The custom wrapper is the only reason HTTP/3 is left out.

> 🔧 **Fix:** Every transport Caddy serves (HTTP/1.1, HTTP/2 and HTTP/3) must report the same server-certificate placeholders for the same connection policy.

---

### 🔵 3 · The description's `LocalCertificate` / `go1.27` design is not what the diff ships

`modules/caddyhttp/servercert.go:26` · Reviewers and future maintainers will expect a stdlib-backed, build-tagged path that does not exist.

The description says extraction "is backed by `tls.ConnectionState.LocalCertificate` using a `//go:build go1.27` tag … with a graceful fallback". The diff has no build tag and never reads `LocalCertificate`. Instead, the second commit adds the hand-built mechanism: an exported context key whose value can have either of two shapes, a connection wrapper, and two duck-typed interfaces with two separate unwrap loops (`findServerCertHolder` in caddyhttp and `recordServerCert` in caddytls). The key's declaration:

```go
// ServerCertCtxKey is the context key for the server certificate.
// The value in the context can be an *x509.Certificate or a func() *x509.Certificate.
const ServerCertCtxKey caddy.CtxKey = "tls_server_cert"
```

The toolchain on this machine is Go 1.27.1, and its `crypto/tls/common.go:331` already provides `LocalCertificate [][]byte`. If the stdlib path is the intended one, findings 1 and 2 go away along with this machinery, and the remaining open point is what Go 1.26 builds should do. Was the switch to this mechanism deliberate, and if so, why?

> 🔧 **Fix:** Make the description and the code describe the same mechanism. If any fallback for Go versions before 1.27 is kept, it must meet the invariants in #1 and #2.

---

### 🟡 4 · The handshake-side behavior has no test

`modules/caddytls/connpolicy.go`, `modules/caddyhttp/servercert.go` and `modules/caddyhttp/app.go` change, and no test reaches these cases. The unit test in `replacer_test.go` sets `ServerCertCtxKey` directly and bypasses the wrapper. The integration test covers only one certificate over TCP.

| Case | Input | Expected |
|---|---|---|
| HTTP/3 request | the integration config from `tlsservercert_test.go`, requested over HTTP/3 | body contains the same subject as over HTTP/2 |
| resumed session after the selected certificate changes | full handshake with cert A, then a policy or cache change so selection would now pick cert B, then a resumed handshake | placeholder reports cert A, the certificate the session was established with |
| SNI where certificate selection fails | an unmatched name with on-demand `ask` denying it | handshake fails as on main, and the decision function runs once |

> 🔧 **Fix:** Each row has a test that goes red against the current diff, and `TestTLSServerCertResumedHandshake` keeps passing.
