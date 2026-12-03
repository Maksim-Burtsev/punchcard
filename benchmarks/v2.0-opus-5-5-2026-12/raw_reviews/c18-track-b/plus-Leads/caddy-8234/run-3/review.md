## 🔴 Wrong shape. Talk before more code.

The way this change captures the server certificate needs to be replaced, not patched. It makes Caddy pick a certificate twice on every TLS handshake, it reports a certificate that may never have been sent on resumed connections, and it never captures one on HTTP/3. The PR description says the change uses the stdlib field `tls.ConnectionState.LocalCertificate`, but the diff doesn't use it. Settle which approach is intended (#3) before the rest of the list matters.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Every TLS handshake now selects its certificate twice, doubling on-demand `ask` calls and issuance attempts | `modules/caddytls/connpolicy.go:137` |
| 2 | 🟡 DESIGN | Server placeholders are silently empty on HTTP/3 and report a re-selected certificate on resumed connections | `modules/caddyhttp/app.go:516` |
| 3 | 🔵 QUESTION | The description says the change uses `LocalCertificate` behind a go1.27 build tag; the diff builds a listener-wrapping side channel instead | `modules/caddyhttp/servercert.go:29` |
| 4 | 🟡 DESIGN | The shared client/server refactor silently changes existing `client.*` placeholders when no client certificate is presented | `modules/caddyhttp/replacer.go:579` |
| 5 | 🟡 DESIGN | The recorder contract lives in two packages as two duck-typed interfaces with two different unwrap walks | `modules/caddytls/connpolicy.go:955` |
| 6 | 🟡 DESIGN | The server-certificate capture path has untested cases | `modules/caddyhttp/replacer.go`, `servercert.go`, `caddytls/connpolicy.go` |

---

### 🔴 1 · Every TLS handshake now selects its certificate twice, doubling on-demand `ask` calls and issuance attempts

`modules/caddytls/connpolicy.go:137` · Anyone running on-demand TLS gets two `ask` requests and up to two CA issuance attempts per handshake for a name that isn't cached. Every other site pays for certificate selection twice.

The diff adds an early call to `GetCertificate` inside `getConfigForClient` at `modules/caddytls/connpolicy.go:137`:

```go
			if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
				if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil { // ← error discarded
					recordServerCert(hello.Conn, cert)
				}
			}
			return pol.TLSConfig, nil // ← crypto/tls then calls GetCertificate again on this config
```

That `GetCertificate` is the full wrapper from `buildStandardTLSConfig`. It runs the handshake-context module and certmagic's `GetCertificateWithContext`. For an uncached on-demand name, certmagic runs `checkIfCertShouldBeObtained` → `DecisionFunc` → the `ask` HTTP endpoint, and may start issuance. A finder ran a counting `GetCertificate` through `ConnectionPolicies.TLSConfig`: the base made 1 call per handshake (1 when it errors), and this PR makes 2 (2 when it errors).

Because the first call's error is thrown away, a denied or failing name repeats the whole sequence: two `ask` requests and two obtain attempts against the CA's rate limits. The `tls_get_certificate` event and the tls-alpn-01 "served key authentication certificate" log also fire twice. All of this runs inside `GetConfigForClient`, which used to only match policies.

> 🔧 **Fix:** certificate selection runs exactly once per handshake, and its error reaches crypto/tls. Fresh-handshake recording keeps working, and on-demand `ask` and issuance happen at most once per handshake.

---

### 🟡 2 · Server placeholders are silently empty on HTTP/3 and report a re-selected certificate on resumed connections

`modules/caddyhttp/app.go:516` · On HTTP/3, logs and headers built from `{tls_server_*}` come out empty. On a resumed connection they can describe a certificate the client never validated.

The diff stores the getter only in the `http.Server` `ConnContext`, at `modules/caddyhttp/app.go:516`:

```go
					ctx = context.WithValue(ctx, ServerCertCtxKey, holder.ServerCertificate)
```

The HTTP/3 server's only `ConnContext` is in `modules/caddyhttp/server.go:1245`, and it is set only when WebTransport is enabled:

```go
		h3.ConnContext = func(ctx context.Context, c *quic.Conn) context.Context {
			return context.WithValue(ctx, rawQUICConnCtxKey, c)
		}
```

For QUIC, `hello.Conn` is quic-go's internal address-only conn, so `recordServerCert` finds no recorder either. `req.TLS` is non-nil on h3, so every `server.*` placeholder resolves to the empty dummy certificate with no error. Both finders reached this by reading the code; it was not run.

On TLS 1.3 PSK resumption, crypto/tls skips `pickCertificate`. The only value recorded is the one from finding #1's early call: whatever certmagic selects now, not the certificate the session was first established with. After a renewal or rotation those differ. The integration test's resumed request goes red when that block is removed, so resumption depends entirely on it.

> 🔧 **Fix:** on every transport Caddy serves, `server.*` placeholders either describe the certificate actually presented on that connection or are clearly absent. They never report a certificate the client didn't see.

---

### 🔵 3 · The description says the change uses `LocalCertificate` behind a go1.27 build tag; the diff builds a listener-wrapping side channel instead

`modules/caddyhttp/servercert.go:29` · Reviewers approving the description would be approving a mechanism this diff doesn't contain.

The diff adds a new recorder interface at `modules/caddyhttp/servercert.go:29`, wraps every TLS listener, and records from inside certificate selection:

```go
type serverCertHolder interface {
	SetServerCertificate(*x509.Certificate)
	ServerCertificate() *x509.Certificate
}
```

Go 1.27.1's `crypto/tls/common.go:328` already exposes what the description promises, and the replacer already receives `req.TLS`:

```go
	// LocalCertificate is the certificate chain presented to the peer, if any,
	// during the handshake. This field is only populated for connections which
	// are not resumed (DidResume is false).
	LocalCertificate [][]byte
```

Nothing in the diff reads `LocalCertificate`, and there is no `//go:build go1.27` file. That field is filled in by the same code path QUIC uses, so it would avoid #1 and the HTTP/3 gap in #2. Its documented limitation is resumption, and that is exactly what the side channel was built to work around. If resumed connections must carry the certificate, that is a decision about session-ticket contents, not about wrapping listeners. Which design is intended?

> 🔧 **Fix:** the description and the diff describe the same mechanism, and the resumed-connection behavior is a stated decision rather than a side effect.

---

### 🟡 4 · The shared client/server refactor silently changes existing `client.*` placeholders when no client certificate is presented

`modules/caddyhttp/replacer.go:579` · Existing configs that emit `{tls_client_fingerprint}` or `client.certificate_pem` on TLS connections without a client certificate now get empty values.

The refactor adds empty-`Raw` guards to the shared switch at `modules/caddyhttp/replacer.go:579`, and these now apply to `client.*` as well:

```go
		switch subfield {
		case "fingerprint":
			if len(cert.Raw) == 0 { // ← now also hit by the no-client-cert dummy
				return nil, true
			}
			return fmt.Sprintf("%x", sha256.Sum256(cert.Raw)), true
```

A finder ran a TLS state with no peer certificates through both trees. In the base, `client.fingerprint` returned `"e3b0c44298fc…b855"` and `client.certificate_pem` returned an empty `BEGIN/END CERTIFICATE` block. In this PR, both return `<nil>`. The new value may well be the better one, but it is a behavior change hidden inside a refactor. The description doesn't mention it and no test pins either value.

> 🔧 **Fix:** the `client.*` output change ships as its own stated, tested change, or the refactor keeps the old `client.*` output unchanged.

---

### 🟡 5 · The recorder contract lives in two packages as two duck-typed interfaces with two different unwrap walks

`modules/caddytls/connpolicy.go:955` · If either side's method name or unwrap rule changes, recording stops with no compile error, and some listener-wrapper setups already fall through the gap.

The writer side, in `caddytls` at `modules/caddytls/connpolicy.go:955`:

```go
type serverCertificateRecorder interface {
	SetServerCertificate(*x509.Certificate)
}
```

The reader side, in `caddyhttp` at `modules/caddyhttp/servercert.go:29`, repeats the method:

```go
type serverCertHolder interface {
	SetServerCertificate(*x509.Certificate)
	ServerCertificate() *x509.Certificate
}
```

The two packages agree only on a method name, and each has its own unwrap loop. `findServerCertHolder` follows `tlsNetConn`, `Unwrap` and `NetConn`; `recordServerCert` follows only `Unwrap` and `NetConn`. With a listener wrapper placed after `tls` and only one of h1/h2 enabled, `ConnContext` receives `tlsStateConn{http2StateConn{…}}`. `http2StateConn` exposes neither `Unwrap` nor `NetConn`, so the walk stops and the placeholders come out empty. This was found by reading the code, not by running it. If the design in #3 survives, the contract needs one declaration.

> 🔧 **Fix:** the record/lookup contract is declared once and walked by one rule. A post-TLS listener wrapper still yields the recorded certificate.

---

### 🟡 6 · The server-certificate capture path has untested cases

`modules/caddyhttp/replacer.go`, `modules/caddyhttp/servercert.go` and `modules/caddytls/connpolicy.go` change, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| Server cert differs from client cert | unit request whose `ServerCertCtxKey` cert differs from `PeerCertificates[0]` | `server.subject` and `server.fingerprint` differ from the `client.*` values |
| Getter branch in `getTLSServerCert` | `ServerCertCtxKey` holding a `func() *x509.Certificate` | values resolve as they do for the direct `*x509.Certificate`; today only the integration test covers this branch |
| Untested server fields | certificate with email/URI SANs | exact `public_key`, `public_key_sha256`, `certificate_der_base64`, `san.emails.0`, `san.uris.0` values |
| Per-connection SNI selection | two certs with different tags, two SNI policies, a connection to each | each connection reports its own `server.subject` |
| Post-TLS listener wrapper | `listener_wrappers: [tls, <wrapper>]`, `protocols: ["h1"]` | `server.subject` is populated |
| HTTP/3 | h3 request | `server.subject` is populated, or documented as absent |
| Single selection per handshake | counting `GetCertificate` behind `ConnectionPolicies.TLSConfig` | called once per fresh handshake |

> 🔧 **Fix:** each row has a test that goes red with the change reverted, or with the case's guarantee removed.
