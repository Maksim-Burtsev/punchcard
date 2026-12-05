## 🔴 Wrong shape. Talk before more code.

This should not merge in its current form. A human needs to decide where the server certificate's identity should live before more code is written. The description says the change reads `tls.ConnectionState.LocalCertificate` behind a `go1.27` build tag, but the diff does neither: `git diff` has no build tag and no `LocalCertificate` read. Instead, the second commit wraps every TLS connection and changes the shared TLS policy layer so that it selects the certificate a second time.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 WRONG SHAPE | The shared TLS policy layer selects the certificate a second time on every handshake to feed one HTTP placeholder | `modules/caddytls/connpolicy.go:137` |
| 2 | 🟠 RESHAPE | A mutable connection wrapper keeps a shadow copy of the served certificate, set and read through two copies of the same duck-typed unwrap loop | `modules/caddyhttp/servercert.go:35` |
| 3 | 🟡 DESIGN NOTE | A new exported context key accepts two value types, and only one is ever written by Caddy itself | `modules/caddyhttp/servercert.go:27` |

---

### 🔴 1 · The shared TLS policy layer selects the certificate a second time on every handshake to feed one HTTP placeholder

`modules/caddytls/connpolicy.go:137` · *Principle:* **Fix the fault where it is produced, not where it surfaces** — Steve McConnell (*Code Complete*), Mark Seemann (*Code That Fits in Your Head*).

`ConnectionPolicies.TLSConfig` is the shared handshake entry point. HTTP/1–2 gets it at `modules/caddyhttp/app.go:553`, and HTTP/3 reuses the same `tlsCfg` at `modules/caddyhttp/server.go:1127`. With this change, every handshake that matches a policy runs the policy's whole `GetCertificate` twice, and the extra result is thrown away except for a side effect. That call runs more than a lookup. It includes the configured handshake-context module (`p.handshakeContext.HandshakeContext(hello)`, just above `connpolicy.go:333`) and the certmagic selection. So every handshake now pays for that work twice, and third-party handshake-context modules run twice per handshake for an HTTP display feature. The second derivation is also a copy of a fact that `crypto/tls` already records itself.

In `modules/caddytls/connpolicy.go:137–141`, the policy loop now calls `GetCertificate` speculatively:

```go
if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
	if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil {   // ← second selection, result discarded
		recordServerCert(hello.Conn, cert)                              // ← only purpose: side-channel write
	}
}
return pol.TLSConfig, nil   // crypto/tls then calls the same GetCertificate again (which also records, :337)
```

The standard library already keeps the authoritative value, as `go/1.27.1/src/crypto/tls/common.go:328–331` shows:

```go
// LocalCertificate is the certificate chain presented to the peer, if any,
// during the handshake. This field is only populated for connections which
// are not resumed (DidResume is false).
LocalCertificate [][]byte
```

> 🧭 **Alternative:** Delete the block at `connpolicy.go:137–141` and the `recordServerCert` call at `:337`. Take the server certificate from `r.TLS.LocalCertificate[0]` in `getReqTLSReplacement`; the PR description already proposes this source. Resumed sessions are the real gap. The right home for that is the session ticket: `tls.Config.WrapSession`/`UnwrapSession` can bind the certificate identity to the ticket, and the TODO at `connpolicy.go:413–419` already names that seam for the same "server identity on resumption" problem. Alternatively, document that server placeholders are empty when `{http.request.tls.resumed}` is true. In every case, `crypto/tls`'s own choice stays the single source, and `caddytls` handshakes stay free of HTTP concerns.

---

### 🟠 2 · A mutable connection wrapper keeps a shadow copy of the served certificate, set and read through two copies of the same duck-typed unwrap loop

`modules/caddyhttp/servercert.go:35` · *Principle:* **Give every fact one authoritative home** — Martin Kleppmann & Chris Riccomini (*Designing Data-Intensive Applications*), Martin Fowler (*Patterns of Enterprise Application Architecture*).

The served certificate is already part of the TLS connection state. This change adds a second, mutex-guarded copy on a new `net.Conn` wrapper, inserted only on the TCP TLS path (`modules/caddyhttp/app.go:614`). Two packages coordinate through it only by agreeing on method names. `caddytls` writes through its own `serverCertificateRecorder` interface (`connpolicy.go:955`) and its own unwrap loop (`connpolicy.go:975–984`). `caddyhttp` reads through `serverCertHolder` and a different unwrap loop that also knows about `tlsNetConn()` (`servercert.go:70–86`). The two copies already differ, so anyone who later changes a listener wrapper must keep both loops in agreement by hand. Because the wrapper sits only in the TCP listener chain, HTTP/3, which has its own `h3.ConnContext` (`server.go`, `buildHTTP3Server`), would need yet another copy of this plumbing.

From `modules/caddyhttp/servercert.go:35–39` and `:75–80`:

```go
type tlsServerConn struct {
	net.Conn
	mu   sync.Mutex
	cert *x509.Certificate   // ← shadow of the chain crypto/tls already holds
}
...
if u, ok := c.(interface{ tlsNetConn() net.Conn }); ok {   // ← reader's walk knows tlsNetConn;
	c = u.tlsNetConn()                                    //   the writer's walk in caddytls does not
} else if u, ok := c.(interface{ Unwrap() net.Conn }); ok {
```

The codebase already has a way to reach the real TLS state lazily from the connection (`modules/caddyhttp/app.go:508–513`, consumed at `server.go:610`):

```go
if nc, ok := c.(interface{ tlsNetConn() net.Conn }); ok {
	getTlsConStateFunc := sync.OnceValue(func() *tls.ConnectionState {
		tlsConnState := nc.tlsNetConn().(connectionStater).ConnectionState()
```

> 🧭 **Alternative:** Delete `servercert.go`, the listener wrap at `app.go:614`, the `ConnContext` hook at `app.go:515–517`, and `recordServerCert` together with its interface in `caddytls`. Read the certificate from `req.TLS`, which this mechanism already fills in on every path, and parse `LocalCertificate[0]` at most once per request. Keep the unified client/server `subfield` switch in `replacer.go`; that refactor is sound on its own.

---

### 🟡 3 · A new exported context key accepts two value types, and only one is ever written by Caddy itself

`modules/caddyhttp/servercert.go:27` · *Principle:* **Publish a contract at every boundary** — Dave Thomas & Andy Hunt (*The Pragmatic Programmer*), Titus Winters, Tom Manshreck & Hyrum Wright (*Software Engineering at Google*).

`ServerCertCtxKey` is exported from `caddyhttp`, which plugins import, so it becomes public API that is hard to remove later. Its documented contract accepts either an `*x509.Certificate` or a `func() *x509.Certificate`, and every reader must check both (`replacer.go:672–677`). The only production writer stores the func (`app.go:516`). The certificate form is used only by the unit test (`replacer_test.go`, `ctx = context.WithValue(ctx, ServerCertCtxKey, cert)`). The existing sibling key, `tlsConnectionStateFuncCtxKey`, is unexported and has a single type (`server.go:2021`, `:610`).

```go
// The value in the context can be an *x509.Certificate or a func() *x509.Certificate.
const ServerCertCtxKey caddy.CtxKey = "tls_server_cert"   // ← exported, dual-typed
```

> 🧭 **Alternative:** If card 2's change is adopted, this key goes away entirely. If any key survives, make it unexported and give it one value type, following `tlsConnectionStateFuncCtxKey`. Tests can then set `req.TLS` directly instead of the context value.