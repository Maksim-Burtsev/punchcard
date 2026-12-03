## 🟠 Ship after #1.

Finding #1 must be fixed before merge: every TLS handshake now picks its certificate twice and throws away the first error. Findings #2–#5 can follow, ideally in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Every TLS handshake now selects its certificate twice and discards the first error | `modules/caddytls/connpolicy.go:137` |
| 2 | 🟡 DESIGN | The server cert rides a side channel that HTTP/3 and some listener-wrapper setups never reach | `modules/caddyhttp/app.go:613` |
| 3 | 🟡 DESIGN | Client placeholders silently change value on TLS requests without a client cert | `modules/caddyhttp/replacer.go:581` |
| 4 | 🔵 QUESTION | The description promises a `LocalCertificate` design the diff does not contain | `modules/caddyhttp/servercert.go` |
| 5 | 🟡 DESIGN | The server-cert wiring and the client-side side effect have no test that can fail | `modules/caddyhttp/replacer_test.go`, `modules/caddytls/connpolicy.go` |

---

### 🔴 1 · Every TLS handshake now selects its certificate twice and discards the first error

`modules/caddytls/connpolicy.go:137` · Two groups pay for this. Operators using on-demand TLS, external cert managers or `tls_get_certificate` event handlers get every side effect twice per handshake. On resumed sessions, users see a certificate that was never presented.

The diff adds a full certificate selection inside `GetConfigForClient`, which crypto/tls calls before it runs its own selection:

```go
if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
	if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil { // ← error dropped
		recordServerCert(hello.Conn, cert)
	}
}
```

`pol.TLSConfig.GetCertificate` is the `buildStandardTLSConfig` closure. On a fresh handshake crypto/tls calls it again, and it now also records the cert:

```go
cert, err := cfg.GetCertificateWithContext(ctx, hello)
if err != nil {
	return nil, err
}
recordServerCert(hello.Conn, cert)
```

A loopback probe counted the calls on the policy's `GetCertificate`:
- TLS 1.3 fresh handshake: `calls=2`
- TLS 1.3 resumed handshake: `calls=1`
- TLS 1.2 fresh handshake: `calls=2`
- TLS 1.2 resumed handshake: `calls=2`

Before this diff it was one call on a fresh handshake and none on a TLS 1.3 resumption.

In certmagic v0.25.6, each extra call does real work:
- emits `tls_get_certificate` again;
- runs the handshake-context module again;
- queries `OnDemand.Managers` again on a cache miss;
- for an uncached name, asks the on-demand `ask` endpoint again;
- can start a blocking on-demand issuance inside `GetConfigForClient`, whose failure is swallowed and then retried by the real call.

For a denied name, the `ask` endpoint is now hit twice per handshake.

On TLS 1.3 resumption, this extra call is the only thing that records a cert. It records whatever selection returns now, which after a renewal is not the certificate the session was established under. Go 1.27 leaves `LocalCertificate` empty for resumed sessions precisely so that it never reports such a cert.

> 🔧 **Fix:** certificate selection, and its error, still happens exactly once per handshake. A resumed session reports the certificate it was originally established with (or nothing), never a fresh selection. A full handshake still aborts when selection fails.

---

### 🟡 2 · The server cert rides a side channel that HTTP/3 and some listener-wrapper setups never reach

`modules/caddyhttp/app.go:613` · Anyone using `{http.request.tls.server.*}` over HTTP/3, or behind a post-TLS listener wrapper with only HTTP/1 or only HTTP/2 enabled, gets empty values. `server.serial` renders as `<nil>`. The matching `client.*` placeholders keep working in both cases.

Client cert placeholders come from `tls.ConnectionState`. The server cert instead comes from a new wrapper that only the TCP path installs:

```go
						// track server certificate selected during TLS handshake
						ln = &tlsServerCertListener{Listener: ln}
						// create TLS listener - this enables and terminates TLS
						ln = tls.NewListener(ln, tlsCfg)
```

HTTP/3 gets the same `tlsCfg` (`app.go:675`), so it still pays for the double selection in #1. But for QUIC, `hello.Conn` is quic-go's fake conn, `recordServerCert` finds no recorder, and the h3 `ConnContext` never sets `ServerCertCtxKey`.

On TCP, the reader has to walk back down the conn chain to find the recorder. The walk in `findServerCertHolder` at `modules/caddyhttp/servercert.go:70` stops at any conn that exposes none of three methods:

```go
func findServerCertHolder(c net.Conn) serverCertHolder {
	for c != nil {
		if h, ok := c.(serverCertHolder); ok {
			return h
		}
		if u, ok := c.(interface{ tlsNetConn() net.Conn }); ok {
			c = u.tlsNetConn()
		} else if u, ok := c.(interface{ Unwrap() net.Conn }); ok {
			c = u.Unwrap()
		} else if u, ok := c.(interface{ NetConn() net.Conn }); ok {
			c = u.NetConn()
		} else {
			break // ← http2StateConn / http2Conn expose none of these
		}
	}
```

With a post-TLS wrapper and only one of h1/h2 enabled, `http2Listener` returns `tlsStateConn{http2StateConn{…}}`, and the walk ends there.

The same unwrap walk is written a second time in `recordServerCert` in `caddytls`. Each side defines its own interface (`serverCertHolder` / `serverCertificateRecorder`), so the two packages share an unwritten protocol.

> 🔧 **Fix:** the server certificate should come from the same per-connection TLS state that client placeholders use, so that every transport that sets `req.TLS` (TCP, wrapped TCP, QUIC) yields the same `server.*` values. The existing listener-wrapper and HTTP/3 behavior must keep working.

---

### 🟡 3 · Client placeholders silently change value on TLS requests without a client cert

`modules/caddyhttp/replacer.go:581` · Any config, matcher or log field that reads `{tls_client_fingerprint}` or `{tls_client_certificate_pem}` on a TLS request without a client cert now gets empty values or the `ReplaceKnown` default. This PR presents itself as purely additive.

The diff merged the client and server branches into one, and added empty-`Raw` guards there:

```go
		case "fingerprint":
			if len(cert.Raw) == 0 {
				return nil, true
			}
			return fmt.Sprintf("%x", sha256.Sum256(cert.Raw)), true
```

When there is no peer cert, the client branch still substitutes the dummy cert from #7530 (`cert = new(x509.Certificate)`, line 519). The new guards therefore apply to the client path too.

A probe ran a TLS 1.3 request with no peer certificate through both trees:
- Base: `client.fingerprint` returned `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`, and `client.certificate_pem` returned an empty `CERTIFICATE` PEM block.
- This PR: both return `""`, and `ReplaceKnown` falls back to the caller's default.

The new output is arguably more correct. But it is a behavior change to an existing public placeholder, with no mention in the description and no test.

> 🔧 **Fix:** either keep `client.*` output unchanged for no-cert TLS requests, or make the change deliberately: mention it in the description and add a test pinning the new value.

---

### 🔵 4 · The description promises a `LocalCertificate` design the diff does not contain

`modules/caddyhttp/servercert.go` · Reviewers approving from the description would be approving a design that isn't in the diff.

The description says the feature is "backed by `tls.ConnectionState.LocalCertificate` using a `//go:build go1.27` tag … with a graceful fallback for older toolchains". The diff has no build-tagged file and never references `LocalCertificate`. It ships a listener wrapper, a conn-walking recorder in `caddytls`, and the extra selection from #1.

That field exists in Go 1.27 (`crypto/tls/common.go:328`). A probe confirmed that referencing it compiles once the file carries `//go:build go1.27`. Go documents it as empty on resumed sessions, which is presumably what pushed the design toward the wrapper.

Which design is intended? If it is the wrapper, the description needs rewriting, and the resumption semantics in #1 need a decision. If it is `LocalCertificate`, most of #1 and #2 goes away with it.

> 🔧 **Fix:** the description and the diff describe the same mechanism, including what `server.*` reports on a resumed session.

---

### 🟡 5 · The server-cert wiring and the client-side side effect have no test that can fail

`modules/caddyhttp/replacer_test.go`, `modules/caddytls/connpolicy.go`, `modules/caddyhttp/servercert.go` change, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| server and client certs are different | unit test with distinct fixtures in `ServerCertCtxKey` and `PeerCertificates` (today both hold the same `cert`; making `server.*` read the peer cert passed every test) | `server.subject`/`fingerprint` match the server fixture, not the client one |
| no client cert on a TLS request | `req.TLS` set, no `PeerCertificates`, read `client.fingerprint` / `client.certificate_pem` | the value chosen in #3, pinned |
| `server.public_key`, `public_key_sha256`, `certificate_der_base64` | the TLS request in `TestHTTPVarReplacement` | values from the server fixture |
| selection runs once per handshake | `ConnectionPolicies.TLSConfig` with a counting `GetCertificate`, fresh handshake | exactly one call; a selection error aborts the handshake |
| fresh-handshake recording in `buildStandardTLSConfig` | delete the `recordServerCert` call in `buildStandardTLSConfig` (a probe did this; the integration test still passed) | a fresh handshake still yields `server.*` |
| HTTP/3 request | h3 request to a TLS site | `server.*` populated (or a documented empty value) |
| post-TLS listener wrapper, h1-only | wrapper after the `tls` placeholder, `protocols h1` | `server.*` populated |
| the integration test runs in main CI | `caddytest` skips under `-short`, which `ci.yml:139` uses | real wiring is exercised by the shared build |

> 🔧 **Fix:** each row has a test that goes red with the corresponding production change reverted, and the existing client-placeholder tests keep passing.
