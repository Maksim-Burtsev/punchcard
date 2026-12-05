## 🔴 Wrong shape. Talk before more code.

Before any more code is written, decide with a maintainer where the "which server certificate was presented" fact should come from. Right now the generic TLS handshake layer works it out a second time. The real record is the session itself: `LocalCertificate` on full handshakes, and the session ticket on resumed ones.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 WRONG SHAPE | Generic handshake path re-runs certificate selection to guess what a resumed session presented | `modules/caddytls/connpolicy.go:137` |
| 2 | 🟠 RESHAPE | Duck-typed recorder protocol and conn-unwrap walk duplicated across caddytls and caddyhttp | `modules/caddytls/connpolicy.go:955` |
| 3 | 🟡 DESIGN NOTE | Exported context key accepts two value types, unlike the unexported func-key house pattern | `modules/caddyhttp/servercert.go:27` |

---

### 🔴 1 · Generic handshake path re-runs certificate selection to guess what a resumed session presented

`modules/caddytls/connpolicy.go:137` · *Principle:* **Give every fact one authoritative home** — Martin Kleppmann & Chris Riccomini (*Designing Data-Intensive Applications*), Martin Fowler (*Patterns of Enterprise Application Architecture*).

`ConnectionPolicies.TLSConfig` is the shared policy dispatcher behind every Caddy TLS listener. It now runs certificate selection a second time on every handshake, just so caddyhttp can show it in a placeholder. On a resumed session, the copy it stores is what selection would return now, not the certificate the session was actually established with. Nothing marks it as a derived copy, and nothing can detect when it has drifted from what crypto/tls really presented.

The description says something else. It claims the value comes from `tls.ConnectionState.LocalCertificate` behind a `//go:build go1.27` tag. No build-tagged file exists in the range, and that field is never read.

In `modules/caddytls/connpolicy.go:137`, inside `getConfigForClient`:

```go
if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
    if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil {   // ← second selection, result thrown away except as a recorded guess
        recordServerCert(hello.Conn, cert)
    }
}
return pol.TLSConfig, nil
```

`buildStandardTLSConfig`'s `GetCertificate` also records the certificate on full handshakes (`modules/caddytls/connpolicy.go:333-337`). So two places in one handshake write the same fact.

The repo already names the right place for this. A comment in `modules/caddytls/connpolicy.go:415` lists binding tickets "to the certificate we would serve" through "Wrap/UnwrapSession" as the intended enhancement. On the local Go 1.27 toolchain, `SessionState.Extra` (`crypto/tls/ticket.go:74`) is documented as the slot where `WrapSession`/`UnwrapSession` should store extra data alongside a session.

> 🧭 **Alternative:** Remove the extra `GetCertificate` call from `getConfigForClient` (`connpolicy.go:137-141`). Use the real record of the session instead:
> - **Full handshakes:** read `ConnectionState.LocalCertificate[0]`, behind the go1.27 build tag the description already promises.
> - **Resumed handshakes:** store the leaf's identity (for example its SHA-256) in `SessionState.Extra` via `WrapSession`, and recover it in `UnwrapSession`. This uses the hook the existing TODO at `connpolicy.go:415` already points to.
>
> If resumption support needs more design work, ship the full-handshake placeholders first and leave the server fields empty on resumed sessions. Don't fill them with a guess.

---

### 🟠 2 · Duck-typed recorder protocol and conn-unwrap walk duplicated across caddytls and caddyhttp

`modules/caddytls/connpolicy.go:955` · *Principle:* **Weaken the kind of agreement as distance grows** — Robert C. Martin (*Clean Architecture*), Mark Richards & Neal Ford (*Fundamentals of Software Architecture*).

The writer in caddytls and the reader in caddyhttp work together only because each side declares its own private interface with the same method name. Each side also has its own copy of the logic that unwraps a `net.Conn` chain. The two walks already differ: caddyhttp follows the package-private `tlsNetConn()` hop, and caddytls does not. A new conn wrapper, or a rename on either side, breaks the link silently, because the compiler has no shared type to check.

In `modules/caddytls/connpolicy.go:955`:

```go
type serverCertificateRecorder interface {
	SetServerCertificate(*x509.Certificate)   // ← name-matched against caddyhttp's tlsServerConn
}
...
		if u, ok := conn.(interface{ Unwrap() net.Conn }); ok {
			conn = u.Unwrap()
		} else if u, ok := conn.(interface{ NetConn() net.Conn }); ok {
```

`modules/caddyhttp/servercert.go:29` and `:70` repeat the contract and the walk:

```go
type serverCertHolder interface {
	SetServerCertificate(*x509.Certificate)
	ServerCertificate() *x509.Certificate
}
...
		if u, ok := c.(interface{ tlsNetConn() net.Conn }); ok {   // ← extra hop only this copy knows
```

caddyhttp already imports caddytls (`modules/caddyhttp/app.go:36`, `replacer.go:46`), so one shared definition costs no new dependency.

> 🧭 **Alternative:** If card 1 still needs a per-connection holder, define one exported interface and one unwrap helper in caddytls, and have caddyhttp's `tlsServerConn` implement that interface. Better still, the card 1 reshape removes the conn wrapper, `tlsServerCertListener`, and both walks entirely.

---

### 🟡 3 · Exported context key accepts two value types, unlike the unexported func-key house pattern

`modules/caddyhttp/servercert.go:27` · *Principle:* **Make indirection pay rent** — John Ousterhout (*A Philosophy of Software Design*), Dave Thomas & Andy Hunt (*The Pragmatic Programmer*).

The new key is part of caddyhttp's exported API, and it promises two value shapes:

```go
// The value in the context can be an *x509.Certificate or a func() *x509.Certificate.
const ServerCertCtxKey caddy.CtxKey = "tls_server_cert"
```

Plugin authors would have to support both shapes for good. The repo stores only one. `app.go:516` puts in the `func` form, and the `*x509.Certificate` form is set only in `modules/caddyhttp/replacer_test.go:127`. That is a test-only seam that every caller of `getTLSServerCert` (`replacer.go:668-679`) has to handle.

The neighbouring key for the same kind of data is unexported and has a single shape (`modules/caddyhttp/server.go:2021`):

```go
	tlsConnectionStateFuncCtxKey caddy.CtxKey = "tls_connection_state_func"
```

> 🧭 **Alternative:** Make the key unexported, allow only `func() *x509.Certificate`, and have the test store a closure.

---

I stayed read-only for the whole review: no builds, tests, edits, worktrees, subagents or network access. Every location and snippet above was read from `HEAD`, and the Go stdlib lines came from the Go 1.27.1 toolchain installed on this machine.