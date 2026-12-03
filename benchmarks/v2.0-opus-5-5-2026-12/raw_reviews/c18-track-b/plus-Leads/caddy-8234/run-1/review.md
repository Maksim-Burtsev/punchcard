## 🟠 Ship after #1, #2.

#1 and #2 must be fixed before merge, because the way the PR tracks the certificate runs certificate selection twice on every handshake and reports the wrong certificate on resumed sessions. #3–#5 can be fixed in this PR or filed.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Every TLS handshake now runs certificate selection twice, and the first run's errors are dropped | `modules/caddytls/connpolicy.go:137` |
| 2 | 🔴 BLOCKER | Resumed sessions report a certificate the client never received | `modules/caddytls/connpolicy.go:137` |
| 3 | 🟡 DESIGN | Server placeholders are always empty on HTTP/3 and behind some listener wrappers | `modules/caddyhttp/app.go:515` |
| 4 | 🟡 DESIGN | Existing `client.*` placeholders change their output without saying so | `modules/caddyhttp/replacer.go:580` |
| 5 | 🟡 DESIGN | The production recording path has no unit test | `modules/caddyhttp/servercert.go`, `modules/caddytls/connpolicy.go`, `modules/caddyhttp/replacer.go` |

---

### 🔴 1 · Every TLS handshake now runs certificate selection twice, and the first run's errors are dropped

`modules/caddytls/connpolicy.go:137` · Every operator pays for this. On-demand `ask` endpoints, `get_certificate` HTTP managers, `tls_get_certificate` event handlers and handshake-context modules are now called twice per handshake, and any error from the first call is thrown away.

The diff makes policy selection in `getConfigForClient` call the policy's `GetCertificate` up front, only to record its result:

```go
if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
	if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil { // ← error discarded
		recordServerCert(hello.Conn, cert)
	}
}
return pol.TLSConfig, nil // ← crypto/tls then calls GetCertificate on this config again
```

Each of those calls reaches certmagic, and certmagic fires an event at the top of `GetCertificateWithContext` (`certmagic@v0.25.6/handshake.go:56`):

```go
if cfg.shouldEmit("tls_get_certificate") {
	if err := cfg.emit(ctx, "tls_get_certificate", map[string]any{"client_hello": clientHelloWithoutConn(clientHello)}); err != nil {
```

A finder counted the calls with an instrumented policy behind the real listener chain:

| Handshake | Calls before this PR | Calls with this PR |
|---|---|---|
| TLS 1.2 full | 1 | 2 |
| TLS 1.2 resumed | 1 | 2 |
| TLS 1.3 full | 1 | 2 |
| TLS 1.3 resumed | 0 | 1 |

Some effects of the extra call:
- **On-demand TLS:** a name that is not yet cached now triggers the `ask` check, and possibly a blocking issuance, inside `GetConfigForClient`. If issuance fails, the real call starts it again.
- **TLS 1.3 resumption:** these handshakes now go through cert management where they did not before. An event handler or `ask` that refuses the name has its error swallowed, so the resumption goes ahead anyway.

The recording inside the standard `GetCertificate` closure (`connpolicy.go:333-337`) already sees the certificate actually served on full handshakes. The eager call exists only to cover resumption, which is the subject of #2.

> 🔧 **Fix:** certificate selection runs at most once per handshake, and an error from it reaches crypto/tls. Full handshakes keep recording the certificate they actually served.

---

### 🔴 2 · Resumed sessions report a certificate the client never received

`modules/caddytls/connpolicy.go:137` · Anything that consumes `{http.request.tls.server.*}` can get the wrong certificate on a resumed connection after a certificate rotation. That includes upstream headers, access logs and pinning checks.

On resumption, crypto/tls does not select a certificate (TLS 1.3) or does not send one. The value recorded for these connections therefore comes from the eager call in #1, which asks what certmagic would pick *now*, not what the session was authenticated with. A finder rotated the served certificate from OLD to NEW between two connections that share a client session cache. `presentedPeerCN` below is the certificate the client actually holds for the session:

```
ver=303 conn#1 resumed=true  GetCertificate calls=2 recorded=NEW presentedPeerCN=OLD
ver=304 conn#1 resumed=true  GetCertificate calls=1 recorded=NEW presentedPeerCN=OLD
```

The new integration test (`caddytest/integration/tlsservercert_test.go`) uses one static certificate. It cannot tell "the session's certificate" from "today's certificate", so it passes either way.

Go 1.27 documents why commit 1's `LocalCertificate` approach was dropped: the field is "only populated for connections which are not resumed". The fix is a source that travels with the session, not re-running selection.

> 🔧 **Fix:** on a resumed connection, `server.*` reports the certificate the session was established with, or reports nothing. It never reports a freshly selected certificate. Full handshakes keep their current values.

---

### 🟡 3 · Server placeholders are always empty on HTTP/3 and behind some listener wrappers

`modules/caddyhttp/app.go:515` · On these connections `req.TLS` is set but every `server.*` placeholder is silently empty, and nothing says why.

The diff passes the certificate through a side channel instead of through `req.TLS`, which is where every other `http.request.tls.*` placeholder reads from. Only the TCP `ConnContext` installs the getter:

```go
if holder := findServerCertHolder(c); holder != nil {
	ctx = context.WithValue(ctx, ServerCertCtxKey, holder.ServerCertificate)
}
```

The HTTP/3 server in `buildHTTP3ServerWithWebTransport` at `modules/caddyhttp/server.go:1234` gets the same `tlsCfg`, so it pays the extra selection from #1. But it never sets `ServerCertCtxKey`, and quic-go's `hello.Conn` has no recorder to write to. On TCP, `findServerCertHolder` (`servercert.go:70`) only walks through `tlsNetConn`, `Unwrap` and `NetConn`. A listener wrapper placed after `tls` whose conn exposes none of these hides the holder, and so do `http2Conn` / `http2StateConn`. The caddytls side has a second, separately written walker in `recordServerCert` (`connpolicy.go:975`). The two are linked only by the method name `SetServerCertificate`, so a rename on either side breaks recording without a compile error.

The PR description still describes commit 1's `LocalCertificate` approach behind a `go1.27` build tag. That approach read from `req.TLS` and worked across transports. The diff under review no longer contains it.

> 🔧 **Fix:** `server.*` gets its value from the same per-connection TLS state as the other `tls.*` placeholders, or the transports and wrapper chains it doesn't support are documented. The PR description should match the shipped mechanism.

---

### 🟡 4 · Existing `client.*` placeholders change their output without saying so

`modules/caddyhttp/replacer.go:580` · On a TLS request without a client certificate, `{http.request.tls.client.fingerprint}` and `client.certificate_pem` now return a different value. A config that compared against the old value changes behavior, and neither the description nor a test mentions it.

The refactor that shares the field switch between client and server adds empty-`Raw` guards. These guards also apply to the dummy certificate the client path uses when no peer certificate is present:

```go
switch subfield {
case "fingerprint":
	if len(cert.Raw) == 0 {
		return nil, true // ← new: was sha256("") for client.* before
	}
```

A finder ran the same request (`req.TLS` set, no `PeerCertificates`) against both trees:

```
# main
client.fingerprint ok=true val="e3b0c44298fc…b855"
client.certificate_pem ok=true val="-----BEGIN CERTIFICATE-----\n-----END CERTIFICATE-----\n"
# this PR
client.fingerprint ok=true val=""
client.certificate_pem ok=true val=""
```

The new output is arguably the better one, but this is a behavior change to an existing feature, mixed into a feature PR.

> 🔧 **Fix:** either keep `client.*` output unchanged in this PR, or state the change in the description and pin it with a test. Client requests that do present a certificate keep their current values.

---

### 🟡 5 · The production recording path has no unit test

The changes in `modules/caddyhttp/servercert.go`, `modules/caddytls/connpolicy.go` and `modules/caddyhttp/replacer.go` leave these cases untested:

| Case | Input | Expected |
|---|---|---|
| The context value shape production actually stores | `ServerCertCtxKey` set to the `func() *x509.Certificate` method value, as `ConnContext` stores it. The unit test injects a `*x509.Certificate`, a shape only the test uses. | `server.subject` returns the recorded certificate's subject |
| Server cert distinct from client cert | The fixture uses one certificate as both peer and server cert | `server.*` and `client.*` return different subjects |
| Certificate rotated between full and resumed handshake | Session cache, served cert changed between connections | Resumed `server.*` matches the session's certificate, or is empty (#2) |
| TLS 1.2 resumption | Client `MaxVersion: tls.VersionTLS12` with a session cache | Same assertion as TLS 1.3 |
| h1-only, or a listener wrapper after `tls` | `protocols h1` or a post-TLS wrapper | `server.*` is populated, or its absence is documented (#3) |
| No client cert on a TLS request | `req.TLS` without `PeerCertificates` | `client.fingerprint` value is pinned (#4) |
| No server cert recorded | TLS request without `ServerCertCtxKey` | `server.serial` output is asserted. It currently renders the literal `<nil>`. |
| Unasserted fields | `server.public_key`, `public_key_sha256`, `certificate_der_base64`, `san.emails`, `san.uris` | Each returns the fixture's value |

> 🔧 **Fix:** each row has a test that goes red with the change reverted. The existing client-placeholder tests keep passing.

---

Out of scope, but worth a look: `client.serial` renders `<nil>` when no certificate is present, and this predates the PR.
