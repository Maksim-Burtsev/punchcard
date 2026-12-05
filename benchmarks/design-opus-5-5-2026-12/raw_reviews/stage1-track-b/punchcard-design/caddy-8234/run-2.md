## 🔴 Wrong shape. Talk before more code.

Stop here and agree with a maintainer on where the server-certificate fact comes from before writing more code. Right now the generic TLS connection-policy layer runs certificate selection a second time on every handshake so it can feed one HTTP placeholder feature.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 WRONG SHAPE | Connection policy re-runs certificate selection on every handshake to feed a placeholder | `modules/caddytls/connpolicy.go:137` |
| 2 | 🟠 RESHAPE | A mutable copy of the served certificate on a conn wrapper shadows the handshake's own record | `modules/caddyhttp/servercert.go:35` |
| 3 | 🟡 DESIGN NOTE | Two packages each carry their own interface and conn-unwrap walk for one shared handshake | `modules/caddytls/connpolicy.go:955` |

---

### 🔴 1 · Connection policy re-runs certificate selection on every handshake to feed a placeholder

`modules/caddytls/connpolicy.go:137` · *Principle:* **Fix the fault, not the symptom** — Steve McConnell (*Code Complete*), Mark Seemann (*Code That Fits in Your Head*).

Every HTTPS handshake on every Caddy server pays for this. Certificate selection is the one place where CertMagic lookup, `certificate_selection` policies, the handshake-context module and on-demand issuance run, and it now has a second entry point. That second call exists only so an HTTP placeholder has a value.

`connpolicy.go:137-141` calls the policy's `GetCertificate` from inside `GetConfigForClient`, throws away its error, and records whatever comes back:

```go
if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
	if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil {   // ← second, side-effecting selection
		recordServerCert(hello.Conn, cert)
	}
}
return pol.TLSConfig, nil
```

On a full handshake crypto/tls then calls the same `GetCertificate` again (`handshake_server_tls13.go:487`, `handshake_server.go:273`), and `connpolicy.go:333-337` records the result a second time. On a resumed handshake crypto/tls skips selection entirely (`if hs.usingPSK {` at `handshake_server_tls13.go:478`). The integration test in this change targets exactly that case, so the extra call exists to produce a guess. What gets recorded is the certificate Caddy *would* pick today, not the one the resumed session was authenticated with, and the two can differ after a renewal or a config reload. The repo already names the correct seam for tying a ticket to a certificate in the TODO at `connpolicy.go:413-418` ("Wrap/UnwrapSession? … binding the ticket to the certificate we would serve in a full handshake").

> 🧭 **Alternative:** Delete the extra `GetCertificate` call at `connpolicy.go:137-141` and keep certificate selection in one place. For full handshakes, use the certificate crypto/tls itself records (card 2). For resumptions, carry the leaf fingerprint/DER in `SessionState.Extra` through `tls.Config.WrapSession`/`UnwrapSession` (`common.go:777,793`, `ticket.go:74`), or state openly that `server.*` placeholders are empty on resumed connections. Full handshakes must keep calling selection exactly once.

---

### 🟠 2 · A mutable copy of the served certificate on a conn wrapper shadows the handshake's own record

`modules/caddyhttp/servercert.go:35` · *Principle:* **One authoritative home for every fact** — Martin Kleppmann & Chris Riccomini (*Designing Data-Intensive Applications*), Martin Fowler (*Patterns of Enterprise Application Architecture*).

Every TLS listener now pays for this mirror. `app.go:614` wraps every connection unconditionally, each `Accept` allocates a mutex-guarded struct, and a writer in another package fills it through duck typing. The handshake already has an authoritative record of the certificate it sent.

`servercert.go:35-39` holds the shadow copy:

```go
type tlsServerConn struct {
	net.Conn
	mu   sync.Mutex
	cert *x509.Certificate   // ← mirror of what the TLS handshake already records
}
```

The installed toolchain exposes the real field (`crypto/tls/common.go:328-331`), and `conn.go:1632` fills it in from the handshake:

```go
// LocalCertificate is the certificate chain presented to the peer, if any,
// during the handshake. This field is only populated for connections which
// are not resumed (DidResume is false).
LocalCertificate [][]byte
```

The PR description says the implementation is "backed by `tls.ConnectionState.LocalCertificate` using a `//go:build go1.27` tag". Neither appears in the diff, so the code under review is not the mechanism the description claims. `getReqTLSReplacement` already receives `req.TLS`, and when a listener wrapper hides `*tls.Conn`, the existing `tlsConnectionStateFuncCtxKey` path (`app.go:508-513`, `server.go:609-612`) fills it in.

> 🧭 **Alternative:** Delete `tlsServerConn`, `tlsServerCertListener`, `findServerCertHolder`, `ServerCertCtxKey` and the `app.go:515-516` and `app.go:614` hooks. Read `state.LocalCertificate[0]` inside `getTLSReplacement`, behind the `go1.27` build tag the description already promises, with a no-op file for older toolchains. Handle resumptions with the session-ticket seam from card 1. Client-cert placeholders and the `#7530` dummy-cert behaviour must keep working unchanged.

---

### 🟡 3 · Two packages each carry their own interface and conn-unwrap walk for one shared handshake

`modules/caddytls/connpolicy.go:955` · *Principle:* **Weaken coupling as distance grows** — Robert C. Martin (*Clean Architecture*), Mark Richards & Neal Ford (*Fundamentals of Software Architecture*).

`caddytls` and `caddyhttp` now share an unwritten agreement on method names and unwrap order. Each package keeps its own copy, and nothing ties the two copies together.

`connpolicy.go:955-957` declares `serverCertificateRecorder { SetServerCertificate(*x509.Certificate) }` and walks `Unwrap`/`NetConn` at `connpolicy.go:975-986`. Separately, `servercert.go:29-32` declares `serverCertHolder` with the same setter, and `servercert.go:70-85` walks `tlsNetConn`/`Unwrap`/`NetConn` in a different order. If a listener wrapper is added that only one walk understands, recording or lookup fails silently. On top of that, `servercert.go:26` lets the context value be either `*x509.Certificate` or `func() *x509.Certificate`, so `replacer.go:672-677` has to type-switch twice. Production only ever stores the func (`app.go:516`); only the test at `replacer_test.go:127` stores the bare pointer.

> 🧭 **Alternative:** If card 2 lands, all of this goes away. If a side channel survives anyway, keep one exported interface and one unwrap helper in `caddytls`, and store one value type in the context.

Out of lens (verify with /punchcard): `connpolicy.go:138` discards the `GetCertificate` error, so in a handshake that later fails, a selection failure (including on-demand issuance) may run and be logged twice.