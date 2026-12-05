## 🔴 Wrong shape. Talk before more code.

Stop here and get a maintainer to decide on the mechanism first. HEAD copies "which certificate did the server present" into a side channel by hooking the generic TLS policy layer, and that layer now runs certificate selection a second time on every handshake. Note that the PR description still describes the earlier `go1.27` / `LocalCertificate` design, which the second commit deleted.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 WRONG SHAPE | Generic TLS policy layer re-runs certificate selection to feed a shadow copy of handshake state | `modules/caddytls/connpolicy.go:138` |
| 2 | 🟠 RESHAPE | Two packages each define their own interface and unwrap loop for one undeclared protocol | `modules/caddytls/connpolicy.go:955` |
| 3 | 🟡 DESIGN NOTE | Exported context key accepts two value types, and only one is ever produced | `modules/caddyhttp/servercert.go:26` |

---

### 🔴 1 · Generic TLS policy layer re-runs certificate selection to feed a shadow copy of handshake state

`modules/caddytls/connpolicy.go:138` · *Principle:* **Give every fact one authoritative home** — Martin Kleppmann & Chris Riccomini (*Designing Data-Intensive Applications*), Martin Fowler (*Patterns of Enterprise Application Architecture*).

`caddytls.ConnectionPolicies.TLSConfig` is shared by every app that terminates TLS. To serve one HTTP placeholder, its `GetConfigForClient` now calls the policy's full `GetCertificate` once to record the result. That call goes through certmagic, the handshake-context module and possibly on-demand issuance. crypto/tls then calls the same function again, and that second call also records.

This happens in `modules/caddytls/connpolicy.go:137-141`:

```go
if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
	if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil {   // ← extra selection per handshake
		recordServerCert(hello.Conn, cert)                              // ← shadow write #1
	}
}
```

The same function, built in `buildStandardTLSConfig`, already records at `modules/caddytls/connpolicy.go:332-337`:

```go
cert, err := cfg.GetCertificateWithContext(ctx, hello)
...
recordServerCert(hello.Conn, cert)   // ← shadow write #2, same fact
```

The authoritative fact is the certificate crypto/tls actually sent. The copy here is a guess taken from a callback, and nothing checks it against that fact. Making it work also needed a new conn wrapper slotted under `tls.NewListener` (`modules/caddyhttp/app.go:614`) and a mutex-guarded field on every TLS connection.

The first commit (046983f) had the right shape. It read `tls.ConnectionState.LocalCertificate` behind a `//go:build go1.27` tag, and the PR description still advertises that approach.

> 🧭 **Alternative:** Bring back the `LocalCertificate` read: derive the server leaf from the `*tls.ConnectionState` that `getReqTLSReplacement` already has. Keep it behind the build tag until `go.mod` moves to 1.27, and return no value on older toolchains. Then delete `recordServerCert`, `serverCertificateRecorder`, both `recordServerCert` call sites, `servercert.go`, and the listener wrapping at `app.go:614`. Policy selection, on-demand issuance and handshake-context modules must keep running exactly once per handshake.

---

### 🟠 2 · Two packages each define their own interface and unwrap loop for one undeclared protocol

`modules/caddytls/connpolicy.go:955` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

The writer in `caddytls` and the reader in `caddyhttp` agree on the `SetServerCertificate` method name and nothing else. Each side also has its own conn-unwrapping walk. Renaming the method or adding a new wrapper kind in one package breaks the other without any compile error.

`modules/caddytls/connpolicy.go:955` declares the writer side and walks `Unwrap`/`NetConn` (lines 975-987):

```go
type serverCertificateRecorder interface {
	SetServerCertificate(*x509.Certificate)
}
```

`modules/caddyhttp/servercert.go:29` and `:70-86` repeat the method and use a different unwrap chain, one that also knows the private `tlsNetConn()`:

```go
type serverCertHolder interface {
	SetServerCertificate(*x509.Certificate)   // ← must match caddytls by name only
	ServerCertificate() *x509.Certificate
}
...
if u, ok := c.(interface{ tlsNetConn() net.Conn }); ok {   // ← hop the caddytls copy doesn't know
```

> 🧭 **Alternative:** Card 1's fix deletes both copies. If a recorder has to stay anyway, declare one exported interface and one unwrap helper in `caddytls` (the package that writes), and have `caddyhttp` import them. Don't mirror them by method name.

---

### 🟡 3 · Exported context key accepts two value types, and only one is ever produced

`modules/caddyhttp/servercert.go:26` · *Principle:* **Keep the complexity on the implementer's side of the interface** — John Ousterhout (*A Philosophy of Software Design*), Kent Beck (*Implementation Patterns*).

`ServerCertCtxKey` is a new exported key, so plugins can rely on it. Its contract makes every reader handle two types, yet the only producer (`modules/caddyhttp/app.go:516`, `holder.ServerCertificate`) always stores the func form.

From `modules/caddyhttp/servercert.go:25-27`:

```go
// The value in the context can be an *x509.Certificate or a func() *x509.Certificate.
const ServerCertCtxKey caddy.CtxKey = "tls_server_cert"
```

The extra branch for the unused form is in `modules/caddyhttp/replacer.go:672-677`:

```go
if cert, ok := req.Context().Value(ServerCertCtxKey).(*x509.Certificate); ok {   // ← never produced
	return cert
}
if getter, ok := req.Context().Value(ServerCertCtxKey).(func() *x509.Certificate); ok {
```

> 🧭 **Alternative:** Following card 1 removes the key entirely. If it survives, make it unexported (like `tlsConnectionStateFuncCtxKey` at `server.go:2021`) and give it a single value type.

Out of lens (verify with /punchcard): a resumed TLS 1.3 session skips `GetCertificate`, so the server-cert placeholders come out empty on resumption, despite the "fresh and resumed" claim in the comment at `modules/caddytls/connpolicy.go:959-961`.