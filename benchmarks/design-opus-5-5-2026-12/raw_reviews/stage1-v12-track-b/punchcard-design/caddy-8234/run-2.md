## 🔴 Wrong shape. Talk before more code.

Don't add more code yet. The server certificate is guessed during the handshake by running certificate selection a second time inside the generic `caddytls` policy layer. The description says the value comes from `tls.ConnectionState.LocalCertificate` behind a `go1.27` build tag, but no file in the diff has that tag. A maintainer should decide where the authoritative value comes from before any rework.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 WRONG SHAPE | Generic TLS policy layer predicts the served certificate by re-running selection | `modules/caddytls/connpolicy.go:137` |
| 2 | 🟠 RESHAPE | Second side channel, split across packages, duplicates the existing TLS-state context path | `modules/caddyhttp/servercert.go:70` |
| 3 | 🟡 DESIGN NOTE | Exported context key accepts two value types with one real producer | `modules/caddyhttp/servercert.go:27` |

---

### 🔴 1 · Generic TLS policy layer predicts the served certificate by re-running selection

`modules/caddytls/connpolicy.go:137` · *Principle:* **Give every fact one authoritative home** — Steve McConnell (*Code Complete*), Martin Kleppmann & Chris Riccomini (*Designing Data-Intensive Applications*).

`ConnectionPolicies.TLSConfig` is the shared TLS policy layer. It now runs a full certificate selection inside `GetConfigForClient`, before the handshake picks a certificate, only so the HTTP placeholder code can see which one was chosen. Every handshake on every listener that uses this layer pays for a second selection, which is stored in a mirrored copy. Two places now write that copy: the prediction here and the real selection at line 337. Nothing states which one wins.

In `modules/caddytls/connpolicy.go:137-141`:

```go
if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
	if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil { // ← extra selection, just to record it
		recordServerCert(hello.Conn, cert)                         // ← writer #1 of the mirrored copy
	}
}
```

And in `modules/caddytls/connpolicy.go:333-337`, the real selection writes the same copy again:

```go
cert, err := cfg.GetCertificateWithContext(ctx, hello)
...
recordServerCert(hello.Conn, cert) // ← writer #2
```

The standard library already tracks this value. In the local Go 1.27 toolchain, `crypto/tls/common.go:328-331` defines `LocalCertificate [][]byte`, "the certificate chain presented to the peer… only populated for connections which are not resumed". The PR description says the code uses it, but the diff never does. For resumed sessions, the repo already names the right mechanism in its own TODO at `modules/caddytls/connpolicy.go:415-417`: "Wrap/UnwrapSession … binding the ticket to the certificate we would serve in a full handshake".

> 🧭 **Alternative:** Delete both `recordServerCert` calls and the helper. Read the certificate from the `tls.ConnectionState` that `getReqTLSReplacement` already receives:
> - **Full handshakes:** read `LocalCertificate[0]` in a file built only with `//go:build go1.27`. Under Go 1.26, return the same empty result the placeholders already return when there is no client certificate.
> - **Resumed sessions:** if they need a value, store the certificate's identity in the session ticket through `WrapSession`/`UnwrapSession`. That is the mechanism the existing TODO names, and it keeps the value with the session rather than copying it onto the connection.
>
> Client-certificate placeholders and the shared SAN/fingerprint parsing must keep working.

---

### 🟠 2 · Second side channel, split across packages, duplicates the existing TLS-state context path

`modules/caddyhttp/servercert.go:70` · *Principle:* **Weaken the kind of agreement as distance grows** — Robert C. Martin (*Clean Architecture*), Neal Ford, Rebecca Parsons, Patrick Kua & Pramod Sadalage (*Building Evolutionary Architectures*).

The diff adds several new parts:
- a listener wrapper under the TLS listener (`app.go:614`)
- a mutex-guarded connection wrapper
- two separate loops that unwrap wrapped connections
- two private interfaces in different packages that only match because both use the method name `SetServerCertificate`:
  - `serverCertHolder` at `modules/caddyhttp/servercert.go:29`
  - `serverCertificateRecorder` at `modules/caddytls/connpolicy.go:955`

If either side renames the method or adds another wrapper type, the link breaks without any compile error. The two unwrap loops already differ: only the `caddyhttp` loop knows about `tlsNetConn()`.

In `modules/caddyhttp/servercert.go:70-85`:

```go
func findServerCertHolder(c net.Conn) serverCertHolder {
	for c != nil {
		if h, ok := c.(serverCertHolder); ok {
			return h
		}
		if u, ok := c.(interface{ tlsNetConn() net.Conn }); ok { // ← walker #1
			c = u.tlsNetConn()
		} else if u, ok := c.(interface{ Unwrap() net.Conn }); ok {
		...
```

`modules/caddytls/connpolicy.go:962-986` has a second walker with only the `Unwrap`/`NetConn` cases.

Caddy already has a route from the connection to the request for TLS state. `modules/caddyhttp/app.go:508-513` stores `tlsConnectionStateFuncCtxKey` in the context, and `modules/caddyhttp/server.go:610-611` uses it to fill `r.TLS`.

> 🧭 **Alternative:** Delete `servercert.go`, the `tlsServerCertListener` insertion at `app.go:614`, and the `ServerCertCtxKey` context entry at `app.go:515-517`. Read the server certificate from `r.TLS`, which the existing `tlsConnectionStateFuncCtxKey` path already fills when listener wrappers hide the `*tls.Conn`. The certificate then arrives through the existing `tls.ConnectionState` contract, and no method-name agreement crosses the `caddytls`/`caddyhttp` boundary.

---

### 🟡 3 · Exported context key accepts two value types with one real producer

`modules/caddyhttp/servercert.go:27` · *Principle:* **Make indirection pay rent** — John Ousterhout (*A Philosophy of Software Design*), Dave Thomas & Andy Hunt (*The Pragmatic Programmer*).

`ServerCertCtxKey` is exported, and its contract allows either an `*x509.Certificate` or a `func() *x509.Certificate`. That makes it a public surface plugins can start depending on. I grepped the whole repo: the only non-test producer stores the function form (`modules/caddyhttp/app.go:516`, `holder.ServerCertificate`). The `*x509.Certificate` form is set only in `modules/caddyhttp/replacer_test.go:127`.

In `modules/caddyhttp/replacer.go:672-677`:

```go
if cert, ok := req.Context().Value(ServerCertCtxKey).(*x509.Certificate); ok { // ← only a test produces this
	return cert
}
if getter, ok := req.Context().Value(ServerCertCtxKey).(func() *x509.Certificate); ok {
	return getter()
}
```

> 🧭 **Alternative:** If card 2's change is adopted, this key goes away. If any context key survives, make it unexported with a single value type, and have the test set up state the same way production does.