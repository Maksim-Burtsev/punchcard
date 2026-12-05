## 🔴 Wrong shape. Talk before more code.

Stop and settle with a human where the server certificate should come from before writing more code. The PR description says the value is read from `tls.ConnectionState.LocalCertificate` behind a `//go:build go1.27` tag. The diff ships neither: there is no build tag and no `LocalCertificate` anywhere in the tree. Instead it builds a side channel. The generic `caddytls` policy layer runs certificate selection a second time on every handshake and writes a predicted leaf into a wrapper conn, and `caddyhttp` then has to find that wrapper again.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 WRONG SHAPE | Generic TLS policy dispatcher re-runs certificate selection to keep a predicted shadow copy | `modules/caddytls/connpolicy.go:137` |
| 2 | 🟠 RESHAPE | Two packages agree on an unchecked method name and each hand-rolls its own conn-unwrap walk | `modules/caddytls/connpolicy.go:955` |
| 3 | 🟡 DESIGN NOTE | Exported `ServerCertCtxKey` accepts two value types, one of which only a test writes | `modules/caddyhttp/servercert.go:27` |

---

### 🔴 1 · Generic TLS policy dispatcher re-runs certificate selection to keep a predicted shadow copy

`modules/caddytls/connpolicy.go:137` · *Principle:* **Give every fact one authoritative home** — Martin Kleppmann & Chris Riccomini (*Designing Data-Intensive Applications*), Martin Fowler (*Patterns of Enterprise Application Architecture*).

`ConnectionPolicies.TLSConfig` is the shared TLS entry point. `modules/caddyhttp/app.go:553` uses it, and `listeners.go:575` hands its `GetConfigForClient` to the QUIC path. Every one of those handshakes now pays for a second, discarded certificate selection, done only to fill an HTTP placeholder.

The policy dispatcher at `modules/caddytls/connpolicy.go:137` calls the policy's `GetCertificate` itself, throws away the error, and records the result:

```go
if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
    if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil {   // ← extra selection, error ignored
        recordServerCert(hello.Conn, cert)                              // ← writes a predicted copy
    }
}
return pol.TLSConfig, nil
```

Every policy's `TLSConfig` comes from `buildStandardTLSConfig` (`connpolicy.go:70`). That closure already records the certificate it actually returns to crypto/tls, at `modules/caddytls/connpolicy.go:337`:

```go
cert, err := cfg.GetCertificateWithContext(ctx, hello)
...
recordServerCert(hello.Conn, cert)   // ← second writer to the same slot
return cert, nil
```

So one fact now has two writers, and nothing says which one wins. When crypto/tls never calls `GetCertificate` (the resumption case named in the `recordServerCert` doc comment), the only value stored is the dispatcher's guess, not the certificate the connection actually used. The PR description names the authoritative source, `ConnectionState`. The diff replaces it with mirrored state that lives in the most widely shared TLS code path.

> 🧭 **Alternative:** Delete the extra `GetCertificate` call at `connpolicy.go:137-141`. Read the server certificate from authoritative connection state, as the description proposes, and ship the version-gated file the description promises. Then `getTLSServerCert` derives the value from `req.TLS` the same way `getTLSPeerCert` does. If an interim shape is needed on the current toolchain, record only at the single point where the certificate is returned (`connpolicy.go:337`), and document the server placeholders as unavailable on resumed sessions instead of predicting a value. The `client.*` placeholders and policy selection must behave exactly as before.

---

### 🟠 2 · Two packages agree on an unchecked method name and each hand-rolls its own conn-unwrap walk

`modules/caddytls/connpolicy.go:955` · *Principle:* **Weaken the kind of agreement two parts share as the distance between them grows** — Robert C. Martin (*Clean Architecture*), Mark Richards & Neal Ford (*Fundamentals of Software Architecture*).

`caddytls` and `caddyhttp` are linked only by a private interface on each side that happens to share the method name `SetServerCertificate`. The compiler does not check that match, so renaming it, or adding a wrapper conn that one walker can see through and the other can't, silently turns the placeholders into empty values.

`modules/caddytls/connpolicy.go:955` declares the writer side and walks conns using `Unwrap`/`NetConn`:

```go
type serverCertificateRecorder interface {
    SetServerCertificate(*x509.Certificate)       // ← must match caddyhttp's private interface by name only
}
...
if u, ok := conn.(interface{ Unwrap() net.Conn }); ok {
    conn = u.Unwrap()
} else if u, ok := conn.(interface{ NetConn() net.Conn }); ok {
```

`modules/caddyhttp/servercert.go:70` declares the reader side with a different walk that also follows the package-private `tlsNetConn`:

```go
func findServerCertHolder(c net.Conn) serverCertHolder {
    for c != nil {
        if h, ok := c.(serverCertHolder); ok {
            return h
        }
        if u, ok := c.(interface{ tlsNetConn() net.Conn }); ok {   // ← rule only this copy knows
```

`caddyhttp` already imports `caddytls` (`modules/caddyhttp/app.go:36`), so there is no dependency reason to keep the contract implicit.

> 🧭 **Alternative:** If a recorder survives card 1, define one exported recorder type and one unwrap helper in `caddytls`. `caddyhttp` would construct that type in its listener and look it up with the same helper, which gives one definition and one walk. That keeps the existing `tlsStateConn`/`tlsNetConn` hiding at `http2listener.go:81` intact.

---

### 🟡 3 · Exported `ServerCertCtxKey` accepts two value types, one of which only a test writes

`modules/caddyhttp/servercert.go:27` · *Principle:* **Make indirection pay rent** — John Ousterhout (*A Philosophy of Software Design*), Dave Thomas & Andy Hunt (*The Pragmatic Programmer*).

This adds a new exported context key whose documented contract is "either `*x509.Certificate` or `func() *x509.Certificate`". Every future reader of the key, including third-party modules, has to handle both forms. In this repo, the only production writer stores the func (`modules/caddyhttp/app.go:516`), and the only writer of the bare pointer is `modules/caddyhttp/replacer_test.go:127`.

The dual-type reader is at `modules/caddyhttp/replacer.go:668`:

```go
if cert, ok := req.Context().Value(ServerCertCtxKey).(*x509.Certificate); ok {   // ← only the test writes this form
    return cert
}
if getter, ok := req.Context().Value(ServerCertCtxKey).(func() *x509.Certificate); ok {
    return getter()
}
```

> 🧭 **Alternative:** Keep the key unexported and single-typed, the way the sibling `tlsConnectionStateFuncCtxKey` (`modules/caddyhttp/server.go:2021`) already works. In the test, store a closure that returns the fixture certificate. If card 1 moves the source to `req.TLS`, delete the key entirely.