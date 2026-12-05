## 🔴 Wrong shape. Talk before more code.

Stop adding code until a human agrees on where the server certificate should come from. This change does not read the certificate Go's TLS stack actually presented. It guesses the certificate by running selection a second time inside the generic `caddytls` policy dispatcher, then copies that guess into a new wrapper around the connection.

The description also says the code reads `tls.ConnectionState.LocalCertificate` behind a `//go:build go1.27` tag. Neither exists in the diff. A grep for `go:build` and `LocalCertificate` under `modules/` finds nothing. So the claimed design and the shipped design are different, and the review has to judge the shipped one.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 WRONG SHAPE | Generic policy dispatch re-runs certificate selection to guess what was presented | `modules/caddytls/connpolicy.go:137` |
| 2 | 🟠 RESHAPE | A copy of the certificate on the connection wrapper, kept in step by a method name both packages must spell the same | `modules/caddyhttp/servercert.go:36` |
| 3 | 🟡 DESIGN NOTE | Exported context key that accepts two different value types | `modules/caddyhttp/servercert.go:27` |

---

### 🔴 1 · Generic policy dispatch re-runs certificate selection to guess what was presented

`modules/caddytls/connpolicy.go:137` · *Principle:* **Give every fact one authoritative home** — Martin Kleppmann & Martin Riccomini (*Designing Data-Intensive Applications*), Martin Fowler (*Patterns of Enterprise Application Architecture*).

`ConnectionPolicies.TLSConfig` is the exported, protocol-neutral way policies get chosen. With this change, every ClientHello that matches a policy runs certificate selection once more, only to feed an HTTP placeholder. That covers full handshakes as well, which already run selection in the standard `GetCertificate`, so selection now runs twice there. On a resumed handshake, Go does not present a newly selected certificate, so the value recorded is a prediction of what might be served, not what the client was actually shown.

In `modules/caddytls/connpolicy.go:137`, the dispatcher now has a side effect:

```go
if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
	if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil { // ← second selection, error dropped
		recordServerCert(hello.Conn, cert)                            // ← predicted value written to the conn
	}
}
return pol.TLSConfig, nil
```

The standard library already holds the real fact. In the Go 1.27.1 toolchain (`crypto/tls/common.go:328-331`), `ConnectionState.LocalCertificate` is "the certificate chain presented to the peer… only populated for connections which are not resumed". Caddy already exposes that state on every request through `r.TLS`, filled in at `modules/caddyhttp/server.go:610`. For resumed sessions, the right place for the certificate is the session ticket. `modules/caddytls/connpolicy.go:415` already names that mechanism as the planned way to tie tickets to a server identity:

```go
// APIs that alloaw this (Wrap/UnwrapSession?) but I do not know how to use
```

> 🧭 **Alternative:** Delete lines 137–141 and the `recordServerCert` call at line 337.
>
> - **Full handshakes:** in `getReqTLSReplacement`, take the leaf from `req.TLS.LocalCertificate[0]`, next to `getTLSPeerCert`. This is the shape the description already claims.
> - **Resumed handshakes:** either store the leaf's DER bytes in `SessionState.Extra` via `WrapSession`/`UnwrapSession`, in the same ticket work line 415 anticipates, or document that `tls.server.*` is empty when `{http.request.tls.resumed}` is true.
>
> Either way, `GetConfigForClient` goes back to only choosing a policy.

---

### 🟠 2 · A copy of the certificate on the connection wrapper, kept in step by a method name both packages must spell the same

`modules/caddyhttp/servercert.go:36` · *Principle:* **Weaken the kind of agreement two parts share as the distance between them grows** — Robert C. Martin (*Clean Architecture*), Mark Richards & Neal Ford (*Fundamentals of Software Architecture*).

To carry the guessed value from card 1, the diff adds a mutex-guarded copy of the certificate on a new connection wrapper (`tlsServerConn`). That wrapper has to be inserted at one exact spot in the listener chain (`modules/caddyhttp/app.go:614`).

The link between `caddytls` and `caddyhttp` is only a method name: `SetServerCertificate`. Each package declares its own private interface with that method, and neither is checked against the other at compile time. If someone renames the method, or a listener wrapper hides it, the certificate silently stops being recorded and the placeholders return empty values.

The two walkers that unwrap connections also disagree on how to reach the inner connection. `modules/caddyhttp/servercert.go:70-80` follows `tlsNetConn`, then `Unwrap`, then `NetConn`. `modules/caddytls/connpolicy.go:962-987` follows only `Unwrap` and `NetConn`:

```go
// modules/caddyhttp/servercert.go:29
type serverCertHolder interface {
	SetServerCertificate(*x509.Certificate) // ← must match caddytls by name only
	ServerCertificate() *x509.Certificate
}
```

```go
// modules/caddytls/connpolicy.go:955
type serverCertificateRecorder interface {
	SetServerCertificate(*x509.Certificate) // ← second private copy of the same contract
}
```

> 🧭 **Alternative:** Once card 1's fix reads the certificate from `req.TLS`, delete `servercert.go`, the listener insertion at `app.go:614`, the `ConnContext` addition at `app.go:515`, and `recordServerCert`. Server certificates are then derived from `tls.ConnectionState` exactly the way client certificates already are, with nothing kept in a second place.
>
> The behaviour to keep is the existing #7530 rule in `getTLSReplacement`: a known placeholder resolves to empty when no certificate is available.

---

### 🟡 3 · Exported context key that accepts two different value types

`modules/caddyhttp/servercert.go:27` · *Principle:* **Publish a contract at every boundary** — Dave Thomas & Andy Hunt (*The Pragmatic Programmer*), Titus Winters, Tom Manshreck & Hyrum Wright (*Software Engineering at Google*).

`ServerCertCtxKey` is exported, and its doc comment says the value may be either an `*x509.Certificate` or a `func() *x509.Certificate`. Any plugin that reads it has to handle both forms, the same way `modules/caddyhttp/replacer.go:672-677` does. Once an exported key is public, plugins may depend on both forms, so it is hard to take back.

The existing sibling key, `tlsConnectionStateFuncCtxKey` at `modules/caddyhttp/server.go:2021`, sets the house pattern: unexported, and one function type. Here, the plain-certificate form is used only by `replacer_test.go:127`.

> 🧭 **Alternative:** If card 2's deletion is adopted, this key goes away. If any context key survives, make it unexported and give it one value type, matching `tlsConnectionStateFuncCtxKey`, and change the test to set that same type.