## 🔴 Wrong shape. Talk before more code.

The way the server certificate reaches the request has to be replaced, not patched. The PR records the certificate on a wrapped `net.Conn` and has to pick the certificate a second time to make that work. That doubles certificate selection on every TLS handshake, including on-demand `ask` calls. It still leaves the new placeholders blank on HTTP/3 and reports the wrong certificate on resumed sessions. The PR description says the code uses `tls.ConnectionState.LocalCertificate` behind a `go1.27` build tag. Go 1.27.1 does have that field, but this range has no `go1.27`-tagged file and never reads `LocalCertificate`. Agree with the author on which design is intended before fixing anything.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Every TLS handshake now selects its certificate twice, and a failed selection is silently retried | `modules/caddytls/connpolicy.go:137` |
| 2 | 🔴 BLOCKER | Server placeholders are blank or `<nil>` on HTTP/3 and behind post-TLS listener wrappers | `modules/caddyhttp/app.go:515` |
| 3 | 🟡 DESIGN | Resumed connections report the certificate the server would pick now, not the one the client was given | `modules/caddytls/connpolicy.go:137` |
| 4 | 🔵 QUESTION | Existing client-certificate placeholders change output, and the PR doesn't mention it | `modules/caddyhttp/replacer.go:581` |
| 5 | 🟡 DESIGN | The recording path has no unit test, and the replacer test cannot tell server from client | `modules/caddytls/connpolicy.go`, `modules/caddyhttp/servercert.go`, `modules/caddyhttp/replacer_test.go` |

---

### 🔴 1 · Every TLS handshake now selects its certificate twice, and a failed selection is silently retried

`modules/caddytls/connpolicy.go:137` · This hits every Caddy TLS listener, HTTP/3 included, because they all get their config from `ConnectionPolicies.TLSConfig`. The full certificate lookup now runs twice per handshake, and on-demand TLS sends two permission (`ask`) requests for each rejected name.

The diff adds a certificate lookup inside `GetConfigForClient` and throws away its error:

```go
			if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
				if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil { // ← full selection, error discarded
					recordServerCert(hello.Conn, cert)
				}
			}
			return pol.TLSConfig, nil // ← crypto/tls then calls GetCertificate again on this config
```

A loopback handshake through `ConnectionPolicies.TLSConfig` with a counting `GetCertificate` showed:

| Handshake | base | this PR |
|---|---|---|
| Full | 1 call | 2 calls |
| `GetCertificate` returns an error | 1 call | 2 calls |
| Resumed | 0 calls | 1 call |

Each call runs Caddy's whole `GetCertificate` path: the policy's `handshake_context` module, the certmagic `tls_get_certificate` event, the cache lookup, and on-demand handling.

The `ask` request count was traced by reading, not measured. For a name that is denied or not cached, on-demand goes through certmagic's `checkIfCertShouldBeObtained` and Caddy's `DecisionFunc` (`modules/caddytls/automation.go:313`). That reaches the `ask` HTTP request, which is not cached, so it now runs twice per handshake. If the certificate obtain fails, the obtain can also run twice in a row.

> 🔧 **Fix:** certificate selection runs exactly once per handshake, and its error reaches the handshake once. The `ask` endpoint sees one request per rejected handshake. Resumed sessions do no new certificate lookup.

---

### 🔴 2 · Server placeholders are blank or `<nil>` on HTTP/3 and behind post-TLS listener wrappers

`modules/caddyhttp/app.go:515` · On HTTP/3, which Caddy enables by default, the new `{http.request.tls.server.*}` placeholders never have a certificate. Because they now count as known, they don't stay as literal text or raise an error; they quietly resolve to empty values.

The certificate is only stored in the request context through the TCP server's `ConnContext`:

```go
				if holder := findServerCertHolder(c); holder != nil {
					ctx = context.WithValue(ctx, ServerCertCtxKey, holder.ServerCertificate)
				}
```

The HTTP/3 server sets `ConnContext` only when WebTransport is on, at `modules/caddyhttp/server.go:1245`, and even then it stores only the raw QUIC connection:

```go
		h3.ConnContext = func(ctx context.Context, c *quic.Conn) context.Context {
			return context.WithValue(ctx, rawQUICConnCtxKey, c)
		}
```

`recordServerCert` can't fill the gap there either. quic-go hands `GetConfigForClient` a placeholder conn with no recorder behind it (`quic-go@v0.63.0/internal/handshake/tls_config_go126.go:30`):

```go
			info.Conn = &conn{localAddr: localAddr, remoteAddr: remoteAddr}
```

On TCP, the holder lookup at `modules/caddyhttp/servercert.go:75` only steps through wrappers that expose `tlsNetConn`, `Unwrap` or `NetConn`. In this test, the lookup failed for a listener wrapper placed after `tls` that only embeds `net.Conn`. It also failed for an h1-only or h2-only server, where Caddy's own `http2Conn` (which has no `Unwrap`) sits in the chain.

A replacer probe with `req.TLS` set and no certificate in the context returned `server.serial` as the literal `"<nil>"`, `server.san.dns_names` as `"[]"`, and `server.issuer` as `""`, all reported as known.

> 🔧 **Fix:** every transport that sets `req.TLS`, HTTP/3 included, also provides the server certificate. A request whose server certificate genuinely can't be determined resolves the placeholders the same way on every transport. HTTP/1 and HTTP/2 keep working.

---

### 🟡 3 · Resumed connections report the certificate the server would pick now, not the one the client was given

`modules/caddytls/connpolicy.go:137` · After a certificate renewal, `{http.request.tls.server.*}` on resumed sessions shows a certificate this client never received. Those values then go into logs and headers.

On TLS 1.3 resumption, crypto/tls skips certificate selection. The only value recorded is what the extra lookup returns at that moment:

```go
				if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil {
					recordServerCert(hello.Conn, cert)
```

In the test, the certificate was rotated from serial 111 to 222 before a resumed handshake. The PR recorded serial 222, while the client was using the session authenticated with serial 111. Go's own `LocalCertificate` is left empty on resumed connections, so Go declines to report a certificate in exactly this case. The PR's integration test asserts the opposite: a resumed request still shows a subject.

> 🔧 **Fix:** the server-certificate placeholders on a resumed session either show the certificate that session was authenticated with, or resolve to empty, and the docs say which. Full handshakes keep reporting the certificate that was served.

---

### 🔵 4 · Existing client-certificate placeholders change output, and the PR doesn't mention it

`modules/caddyhttp/replacer.go:581` · This changes what users already see from client-certificate placeholders, which the PR doesn't present as a change. The new empty-`Raw` checks live in the lookup that is now shared, so they also apply to every `client.*` request:

```go
		case "fingerprint":
			if len(cert.Raw) == 0 { // ← now also hit by the client cert placeholder when no client cert was sent
				return nil, true
			}
```

I ran a TLS request with no client certificate through both versions:

| Placeholder | base | this PR |
|---|---|---|
| `client.fingerprint` | `e3b0c442…b855` (SHA-256 of nothing) | `""`, so `ReplaceKnown` now applies its default |
| `client.certificate_pem` | an empty `BEGIN/END CERTIFICATE` block | `""` |
| `client.certificate_der_base64` | `""` | nil, so `ReplaceKnown` now applies its default |

Is this cleanup intended? If so, it belongs in the description and its own test. If not, the shared code needs to keep the old client output.

> 🔧 **Fix:** client-certificate placeholder output either stays exactly as before, or the change is stated and covered by a test.

---

### 🟡 5 · The recording path has no unit test, and the replacer test cannot tell server from client

`modules/caddytls/connpolicy.go`, `modules/caddyhttp/servercert.go`, `modules/caddyhttp/app.go` and `modules/caddyhttp/replacer.go` changed. I applied all of the changes below in one revert, and the unit tests in all three touched packages still passed:
- `recordServerCert` short-circuited
- the listener wrapper and the `ConnContext` wiring removed
- the extra lookup removed
- the `func()` context shape removed
- the empty-`Raw` checks removed
- `server.*` pointed at the peer certificate

The only remaining coverage is the integration test, which I didn't run. These cases have no test:

| Case | Input | Expected |
|---|---|---|
| server and client certificates are different | different certificates in `ServerCertCtxKey` and `PeerCertificates[0]` (`replacer_test.go:127` uses the same one for both) | `server.*` and `client.*` each report their own certificate |
| the context value shape used in production | `ServerCertCtxKey` holding a `func() *x509.Certificate`, the only shape `app.go` stores | server placeholders resolve through the getter |
| certificate is recorded on the accepted connection | a handshake through `tlsServerCertListener` where the `tls.Certificate` has `Leaf == nil` | `findServerCertHolder` on the resulting `*tls.Conn` returns that leaf |
| selection count | a full handshake and a rejected handshake through `ConnectionPolicies.TLSConfig` | `GetCertificate` is called once each |
| HTTP/3 | an h3 request whose response uses `{http.request.tls.server.subject}` | the served certificate's subject |
| no client certificate | a TLS request with no client certificate | `client.fingerprint` and `client.certificate_pem` match whatever #4 decides |

> 🔧 **Fix:** each row has a test that fails when the matching part of the change is reverted, and the existing client-certificate placeholder tests keep passing.

---

I didn't run the integration tests or the full suite, as you asked. The scratch worktrees are removed, and the repository's worktree list is back to how it was.
