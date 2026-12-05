## 🔴 Wrong shape. Talk before more code.

Stop here and agree on where the selected server certificate should come from before writing more code. The PR description says it is read from the TLS connection state behind a build tag. The code does something else: the generic TLS policy layer pushes a copy of the certificate into a wrapped connection, and it runs certificate selection a second time to do so.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 WRONG SHAPE | Policy dispatcher runs certificate selection a second time just to record it | `modules/caddytls/connpolicy.go:138` |
| 2 | 🔴 WRONG SHAPE | Server cert is shadow state passed through a connection wrapper, not read from the TLS state | `modules/caddyhttp/servercert.go:36` |
| 3 | 🟠 RESHAPE | Two diverging copies of the connection-unwrap walk and the recorder interface | `modules/caddytls/connpolicy.go:962` |
| 4 | 🟡 DESIGN NOTE | Exported context key accepts two value types; production stores only one | `modules/caddyhttp/servercert.go:27` |

---

### 🔴 1 · Policy dispatcher runs certificate selection a second time just to record it

`modules/caddytls/connpolicy.go:138` · Every TLS handshake on every server now runs the policy's whole certificate lookup inside `GetConfigForClient`, only to get a side effect. The same lookup also runs at line 333, where it records the certificate again.

*Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

<details>
<summary>Evidence</summary>

In `connpolicy.go:137-141`, the policy dispatcher calls the policy config's `GetCertificate` and then throws away everything except the recording:

```go
if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
    if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil {   // ← extra lookup per handshake
        recordServerCert(hello.Conn, cert)
    }
}
return pol.TLSConfig, nil
```

That `GetCertificate` is the function built at `connpolicy.go:298`. It already records the certificate itself at `connpolicy.go:333-337`:

```go
cert, err := cfg.GetCertificateWithContext(ctx, hello)
...
recordServerCert(hello.Conn, cert)                                    // ← second recording site
```

So `GetConfigForClient` used to only choose a policy. Now it also triggers certificate selection, which is CertMagic's job. As a result there are two places where the certificate gets selected and two places where it gets recorded.

</details>

> 🧭 **Alternative:** Delete lines 137–141. Certificate selection and any recording should happen only inside the `GetCertificate` that crypto/tls already calls (`connpolicy.go:298`).

---

### 🔴 2 · Server cert is shadow state passed through a connection wrapper, not read from the TLS state

`modules/caddyhttp/servercert.go:36` · The TLS handshake already owns which certificate was served. This diff keeps a second, mutex-guarded copy on a new `net.Conn` wrapper that caddytls writes through a duck-typed method. Every listener and connection-wrapper author now has to keep this side channel reachable.

*Principle:* **Give every fact one authoritative home** — Martin Fowler (*Patterns of Enterprise Application Architecture*), Martin Kleppmann & Chris Riccomini (*Designing Data-Intensive Applications*).

<details>
<summary>Evidence</summary>

`servercert.go:36-46` adds a wrapper that holds its own copy of the certificate. `app.go:613-614` wraps every TLS listener with it:

```go
type tlsServerConn struct {
    net.Conn
    mu   sync.Mutex
    cert *x509.Certificate        // ← shadow copy of handshake outcome
}
...
ln = &tlsServerCertListener{Listener: ln}   // app.go:614
```

caddytls writes to it without importing caddyhttp. It only finds the wrapper by matching a method name (`connpolicy.go:955-956`, `SetServerCertificate`). That is an implicit agreement on a name and on unwrapping order between two modules.

The description says extraction is "backed by `tls.ConnectionState.LocalCertificate` using a `//go:build go1.27` tag". A search of the repo for `LocalCertificate` and `go:build go1` finds nothing. The repo already passes the TLS connection state into the request context (`server.go:610`, `app.go:508-513`). The new design goes around it.

</details>

> 🧭 **Alternative:** Do what the description says. Derive the server cert from the TLS connection state the code already exposes (`tlsConnectionStateFuncCtxKey`, `server.go:610`), behind a build tag, and delete `tlsServerConn`, the listener wrapper, and `recordServerCert`. Client-cert placeholders must keep reading from the same state.

---

### 🟠 3 · Two diverging copies of the connection-unwrap walk and the recorder interface

`modules/caddytls/connpolicy.go:962` · Two packages each have their own way of finding the holder: their own interface and their own unwrap loop. They already differ, and a future connection wrapper will have to be taught to both.

*Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Steve McConnell (*Code Complete*).

<details>
<summary>Evidence</summary>

`servercert.go:70-85` (the reader side) unwraps through `tlsNetConn()`, `Unwrap()` and `NetConn()`:

```go
if u, ok := c.(interface{ tlsNetConn() net.Conn }); ok {   // ← only here
    c = u.tlsNetConn()
} else if u, ok := c.(interface{ Unwrap() net.Conn }); ok {
```

`connpolicy.go:962-987` (the writer side) unwraps only through `Unwrap()` and `NetConn()`. It finds the holder through a separate interface, `serverCertificateRecorder` (`connpolicy.go:955`), which mirrors `serverCertHolder` (`servercert.go:29`). The reader and writer can each reach different wrapper layers, and nothing ties the two lists together.

</details>

> 🧭 **Alternative:** If a side channel survives card 2, give it one exported owner in one package, with one interface and one unwrap helper that both sides call.

---

### 🟡 4 · Exported context key accepts two value types; production stores only one

`modules/caddyhttp/servercert.go:27` · The new exported `ServerCertCtxKey` makes plugins accept either `*x509.Certificate` or `func() *x509.Certificate`. Production code stores only the func form. The value form is used only by a test.

*Principle:* **Make indirection pay rent** — Robert C. Martin (*Clean Architecture*), Kent Beck (*Implementation Patterns*).

<details>
<summary>Evidence</summary>

`servercert.go:25-27` documents both forms. `app.go:516` stores `holder.ServerCertificate`, which is a method value (the func form). The plain-value form appears only in `replacer_test.go:127`. `replacer.go:672-677` decodes both. The sibling key `tlsConnectionStateFuncCtxKey` (`server.go:2021`) is unexported and has a single type.

</details>

> 🧭 **Alternative:** Follow the sibling key: keep the key unexported with one value type (the func), and have the test store that same form.