## 🟠 Reshape #1–#3 before merge.

Read the selected certificate from the TLS stack's own connection state instead of copying it through a connection wrapper and a second certificate lookup. Then remove the cross-package duck-typed recorder and the context key that accepts two value types.

The PR description says the server certificate comes from `tls.ConnectionState.LocalCertificate` behind a `//go:build go1.27` tag. The code does something else. Neither `LocalCertificate` nor any `go1.27` build tag appears anywhere in the repo. Instead the diff adds a connection wrapper that keeps its own copy of the certificate, a recorder in `caddytls` that finds that wrapper by duck typing, and a second `GetCertificate` call in the policy-selection callback. The three cards below are about that mechanism.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Mirrored server-cert state, filled by a second certificate-selection call | `modules/caddytls/connpolicy.go:137` |
| 2 | 🟠 RESHAPE | Unwritten duck-typed contract between `caddytls` and `caddyhttp`, with two copies of the unwrap walk | `modules/caddytls/connpolicy.go:955` |
| 3 | 🟡 DESIGN NOTE | Exported context key accepts two value types; one exists only for a test | `modules/caddyhttp/servercert.go:27` |

---

### 🟠 1 · Mirrored server-cert state, filled by a second certificate-selection call

`modules/caddytls/connpolicy.go:137` · *Principle:* **Give every fact one authoritative home** — Martin Kleppmann & Chris Riccomini (*Designing Data-Intensive Applications*), Martin Fowler (*Patterns of Enterprise Application Architecture*).

The TLS stack already tracks which certificate it presented. The installed toolchain is `go1.27.1`, and its `crypto/tls/common.go:328-331` defines `LocalCertificate [][]byte` ("the certificate chain presented to the peer"). This diff keeps a second copy of that fact in a mutex-guarded field on a new `tlsServerConn` wrapper.

That copy is written from two places. The first is the `GetCertificate` callback (`connpolicy.go:337`). The second is a new extra call to `pol.TLSConfig.GetCertificate(hello)` inside the `GetConfigForClient` policy loop, made only so the result can be recorded:

```go
// modules/caddytls/connpolicy.go:137-142
if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
    if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil { // ← certificate selection run a 2nd time, inside policy selection
        recordServerCert(hello.Conn, cert)                            // ← writes to the mirror
    }
}
return pol.TLSConfig, nil
```

So the code that picks a policy now also runs certificate selection, and every TLS handshake on every Caddy server pays for that. Two code paths can write the mirror, and nothing checks it against what the handshake actually presented. Any future change to certificate selection (for example `CertSelection` or the handshake-context module at `connpolicy.go:324-331`) has to keep this second call in step.

> 🧭 **Alternative:** Do what the description says. Delete `tlsServerConn`, `tlsServerCertListener`, `findServerCertHolder`, `recordServerCert`, and both write sites. Add a `//go:build go1.27` helper that parses `req.TLS.LocalCertificate[0]` in `getReqTLSReplacement`, plus a stub for older toolchains that returns nil. `req.TLS` is already filled in through the existing `tlsConnectionStateFuncCtxKey` path (`server.go:610-613`). `LocalCertificate` is not populated on resumed handshakes. If those must be covered, handle that explicitly in the placeholder layer and document it, rather than calling certificate selection a second time inside policy matching.

---

### 🟠 2 · Unwritten duck-typed contract between `caddytls` and `caddyhttp`, with two copies of the unwrap walk

`modules/caddytls/connpolicy.go:955` · *Principle:* **Weaken the kind of agreement as distance grows** — Robert C. Martin (*Clean Architecture*), Neal Ford, Rebecca Parsons, Patrick Kua & Pramod Sadalage (*Building Evolutionary Architectures*).

`caddytls` now depends on a method name that only a private type in `caddyhttp` implements, and neither package states the contract:

```go
// modules/caddytls/connpolicy.go:955-957
type serverCertificateRecorder interface {
    SetServerCertificate(*x509.Certificate) // ← implemented only by caddyhttp's unexported tlsServerConn
}
```

The connection-unwrapping walk is also written twice, and the two copies already differ. `servercert.go:75-76` also follows `tlsNetConn()`. `connpolicy.go:980-983` handles only `Unwrap()` and `NetConn()`:

```go
// modules/caddyhttp/servercert.go:75-80
if u, ok := c.(interface{ tlsNetConn() net.Conn }); ok {   // ← only in this copy
    c = u.tlsNetConn()
} else if u, ok := c.(interface{ Unwrap() net.Conn }); ok {
```

If someone renames the method, adds a wrapper type, or changes which unwrap protocols are followed, they have to update two packages. The compiler won't flag a mismatch, and placeholders would just come back empty. Card 1's fix removes this entire mechanism. If some form of recording survives, keep the type and the single walk in one package and name the contract explicitly.

> 🧭 **Alternative:** Applying Card 1 removes both copies and the cross-package interface. If a recording hook is still needed for resumption, define it once as an exported, documented type in `caddytls` and have `caddyhttp` import it, rather than two packages agreeing on a method name.

---

### 🟡 3 · Exported context key accepts two value types; one exists only for a test

`modules/caddyhttp/servercert.go:27` · *Principle:* **Make indirection pay rent** — John Ousterhout (*A Philosophy of Software Design*), Robert C. Martin (*Clean Architecture*).

`ServerCertCtxKey` is exported, and its documented contract is "an `*x509.Certificate` or a `func() *x509.Certificate`". The only production writer is `app.go:516`, which stores the method value `holder.ServerCertificate` (the func form). The only place that stores a bare `*x509.Certificate` is `replacer_test.go:127`. As a result, `getTLSServerCert` (`replacer.go:672-677`) has a type branch that only the test uses, and both forms are now public API that outside plugins may start relying on.

```go
// modules/caddyhttp/servercert.go:25-27
// ServerCertCtxKey is the context key for the server certificate.
// The value in the context can be an *x509.Certificate or a func() *x509.Certificate.   // ← two forms, one used in production
const ServerCertCtxKey caddy.CtxKey = "tls_server_cert"
```

> 🧭 **Alternative:** With Card 1 applied, the key isn't needed because the certificate comes from `req.TLS`. If a key remains, make it unexported like the sibling `tlsConnectionStateFuncCtxKey` (`server.go:2021`), give it a single value type, and have the test build the request the same way production does.