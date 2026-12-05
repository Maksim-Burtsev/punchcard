# Design review: TLS server certificate placeholders (`bfdbeb4a..HEAD`)

## 🟠 Reshape #1…#3 before merge.
Go back to reading the server certificate from `tls.ConnectionState`. Delete the connection-wrapper mirror and the cross-package recorder protocol, then re-run `/punchcard`.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Selected server cert is mirrored onto a wrapped conn instead of read from the authoritative connection state | `modules/caddytls/connpolicy.go:139` |
| 2 | 🟡 DESIGN NOTE | Duck-typed recorder protocol and conn-unwrap walk duplicated across caddytls and caddyhttp | `modules/caddytls/connpolicy.go:955` |
| 3 | 🟡 DESIGN NOTE | Exported, dual-typed context key diverges from the existing private TLS-state key pattern | `modules/caddyhttp/servercert.go:27` |

---

### 🟠 1 · Selected server cert is mirrored onto a wrapped conn instead of read from the authoritative connection state

`modules/caddytls/connpolicy.go:139` · *Principle:* **Give every fact one authoritative home** — Martin Kleppmann & Chris Riccomini (*Designing Data-Intensive Applications*), Martin Fowler (*Refactoring*).

The generic TLS handshake layer now writes a guessed copy of "which cert was presented" onto whatever `net.Conn` it is handed. The `{http.request.tls.server.*}` placeholders then read that copy, not what the TLS stack actually recorded. That copy only exists on the TCP path: HTTP/3 uses the same `tlsCfg` (`app.go:675`) but its connections are never wrapped (`app.go:614`), so the placeholders silently go empty there. The PR description says the change uses `tls.ConnectionState.LocalCertificate` behind a `go1.27` build tag. That was true of the first commit (`046983f`), but the second commit (`92b7a6f`) deleted that code, so the description no longer matches the code being merged.

In `getConfigForClient`, every handshake now runs certificate selection one extra time, only to feed the mirror:

```go
if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
	if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil {   // ← second CertMagic lookup per handshake
		recordServerCert(hello.Conn, cert)                              // ← predicted, not presented
	}
}
return pol.TLSConfig, nil
```

For normal configs, the `GetCertificate` built at `modules/caddytls/connpolicy.go:333-337` records the cert a second time. On a resumed session, the extra call writes whichever cert selection *would* pick now, which may not be the cert the session was originally established with.

The authoritative value already exists in the toolchain this repo builds with (`go1.27.1/src/crypto/tls/common.go:328-331`):

```go
// LocalCertificate is the certificate chain presented to the peer, if any,
// during the handshake. ...
LocalCertificate [][]byte
```

The first commit read exactly this field (the removed file `replacer_tls_server_go127.go`): `x509.ParseCertificate(cs.LocalCertificate[0])`.

> 🧭 **Alternative:** Restore the `//go:build go1.27` / `!go1.27` pair that derives the cert from `req.TLS.LocalCertificate`. That state already reaches requests through `r.TLS` and the existing `tlsConnectionStateFuncCtxKey` fallback (`server.go:610`). Delete `servercert.go`, `recordServerCert`, the extra `GetCertificate` call, and the listener wrap. For resumed sessions, state plainly that the placeholder is empty because the stdlib doesn't record it, rather than guessing. HTTP/1, HTTP/2 and HTTP/3 must all keep working through the same `ConnectionState` path.

---

### 🟡 2 · Duck-typed recorder protocol and conn-unwrap walk duplicated across caddytls and caddyhttp

`modules/caddytls/connpolicy.go:955` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Steve McConnell (*Code Complete*).

`caddytls` and `caddyhttp` are coupled only through a matching method name (`SetServerCertificate`), with nothing at compile time to catch a mismatch. Each package also has its own copy of the "walk down the wrapped conns" loop, and the two copies already disagree.

The caddytls side is at `modules/caddytls/connpolicy.go:955-984`:

```go
type serverCertificateRecorder interface {
	SetServerCertificate(*x509.Certificate)   // ← must match caddyhttp's method by name only
}
...
	if u, ok := conn.(interface{ Unwrap() net.Conn }); ok {
		conn = u.Unwrap()
	} else if u, ok := conn.(interface{ NetConn() net.Conn }); ok {
```

The caddyhttp side, at `modules/caddyhttp/servercert.go:70-80`, walks a different set of unwrap methods:

```go
if u, ok := c.(interface{ tlsNetConn() net.Conn }); ok {   // ← only this copy knows tlsNetConn
	c = u.tlsNetConn()
} else if u, ok := c.(interface{ Unwrap() net.Conn }); ok {
```

If a listener wrapper is added later, someone has to update both walks, and nothing will flag it if only one gets changed. This card goes away entirely if #1 is adopted. If the mirror is kept, put the interface and the single walk in one place, owned by `caddytls`.

> 🧭 **Alternative:** Delete both with #1. If a mirror survives, export one recorder interface and one unwrap helper from `caddytls` and have `caddyhttp` import them.

---

### 🟡 3 · Exported, dual-typed context key diverges from the existing private TLS-state key pattern

`modules/caddyhttp/servercert.go:27` · *Principle:* **Conform to how this codebase already solves this class of problem** — John Ousterhout (*A Philosophy of Software Design*), George Fairbanks (*Just Enough Software Architecture*).

This adds a new public context key that plugins can read. It allows two different value types, so every reader has to type-switch, and the key would be hard to remove once a plugin depends on it.

```go
// The value in the context can be an *x509.Certificate or a func() *x509.Certificate.
const ServerCertCtxKey caddy.CtxKey = "tls_server_cert"   // ← exported, two value shapes
```

The reader at `modules/caddyhttp/replacer.go:672-676` handles both types. Production code only ever stores the func form (`app.go:516`); the `*x509.Certificate` form is only used by a test (`replacer_test.go:127`). Compare the existing convention at `modules/caddyhttp/server.go:2020-2021`:

```go
// used to get the tls connection state in the context, if available
tlsConnectionStateFuncCtxKey caddy.CtxKey = "tls_connection_state_func"   // ← unexported, one func type
```

> 🧭 **Alternative:** Following #1 removes the need for this key. If a key stays, make it unexported and give it one func type, as `tlsConnectionStateFuncCtxKey` does.

---

Out of lens (verify with /punchcard): the comment at `modules/caddytls/connpolicy.go:959-961` claims the cert is tracked "across both fresh and resumed TLS handshakes", but on resumption the value comes from a fresh selection, not from the session's original certificate.