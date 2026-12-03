## 🟠 Ship after #1, #2.

Fix #1 and #2 before merging: every TLS handshake now selects its certificate twice, and the new placeholders come out blank over HTTP/3, which Caddy turns on by default. #3–#6 can be fixed in this PR or filed.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Every TLS handshake now runs certificate selection twice, including on-demand `ask` checks and external cert managers | `modules/caddytls/connpolicy.go:137` |
| 2 | 🔴 BLOCKER | Server-certificate placeholders are always empty on HTTP/3 requests | `modules/caddyhttp/app.go:515` |
| 3 | 🟡 DESIGN | Existing `tls.client.*` placeholders change output for TLS requests without a client certificate | `modules/caddyhttp/replacer.go:581` |
| 4 | 🟡 DESIGN | The connection-wrapper contract lives as two separate duck-typed copies in `caddytls` and `caddyhttp` | `modules/caddytls/connpolicy.go:955` |
| 5 | 🔵 QUESTION | The description promises `LocalCertificate` behind a Go 1.27 build tag; the diff ships a different mechanism | `modules/caddyhttp/servercert.go:29` |
| 6 | 🟡 DESIGN | The server-certificate plumbing has untested cases | `modules/caddyhttp/servercert.go` |

---

### 🔴 1 · Every TLS handshake now runs certificate selection twice, including on-demand `ask` checks and external cert managers

`modules/caddytls/connpolicy.go:137` · On every server using connection policies, each full handshake now runs the certificate lookup twice, and each resumed handshake runs one lookup it never used to. That load lands on operators' on-demand `ask` endpoints and external certificate managers.

The diff adds this call inside `getConfigForClient`. It runs for every ClientHello, and its error is thrown away:

```go
			if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
				if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil {
					recordServerCert(hello.Conn, cert)
				}
			}
```

The same `GetCertificate` already records the certificate itself, in `buildStandardTLSConfig` at `modules/caddytls/connpolicy.go:333`. crypto/tls calls it again on every full handshake right after `GetConfigForClient` returns:

```go
			cert, err := cfg.GetCertificateWithContext(ctx, hello)
			if err != nil {
				return nil, err
			}
			recordServerCert(hello.Conn, cert)
			return cert, nil
```

In certmagic, a cache miss runs `checkIfCertShouldBeObtained` again on each call. That function calls `OnDemand.DecisionFunc`, which is Caddy's `ask` HTTP request (`certmagic@v0.25.6/handshake.go:490`). So a denied or uncached name now costs two `ask` round-trips per handshake, and the first failure is silently dropped. External cert managers are queried twice the same way. I ran a probe that does one real handshake through `ConnectionPolicies.TLSConfig` with a counting `GetCertificate`:

```
== base
    probe_getcert_count_test.go:40: GetCertificate calls for one full handshake: 1
== this PR
    probe_getcert_count_test.go:40: GetCertificate calls for one full handshake: 2
```

On a resumed handshake the extra call fetches whatever certificate would be selected today, which is not necessarily the one the session was authenticated with.

> 🔧 **Fix:** Each handshake does exactly one certificate selection. The recorded certificate is the one that handshake actually presented. Resumed connections still report a certificate, and the resumed-handshake integration test keeps passing.

---

### 🔴 2 · Server-certificate placeholders are always empty on HTTP/3 requests

`modules/caddyhttp/app.go:515` · With the default protocols (`h1`, `h2`, `h3`), a browser that switches to HTTP/3 through Alt-Svc gets an empty value for every `{http.request.tls.server.*}` placeholder. The same site over HTTP/2 gets the certificate.

The only place `ServerCertCtxKey` is set is the TCP `http.Server.ConnContext`. It finds the holder that the TCP-only `tlsServerCertListener` wrapped around the connection (`app.go:614`):

```go
				if holder := findServerCertHolder(c); holder != nil {
					ctx = context.WithValue(ctx, ServerCertCtxKey, holder.ServerCertificate)
				}
```

The HTTP/3 server gets the same `tlsCfg` but never goes through that listener or that `ConnContext`. Its only `ConnContext` stores the raw QUIC connection, and only when WebTransport is on (`modules/caddyhttp/server.go:1245`). A repo-wide grep finds no other place that writes `ServerCertCtxKey`. With nothing in the context, `getTLSServerCert` returns nil and the dummy-certificate branch produces empty strings. The existing `tls.client.*` placeholders work on HTTP/3 because they read `r.TLS`, which HTTP/3 fills in. The new placeholders depend on a side channel that only TCP feeds.

> 🔧 **Fix:** An HTTP/3 request reports the same server certificate as an HTTP/1 or HTTP/2 request to the same site. Existing HTTP/3 client-certificate placeholders keep working.

---

### 🟡 3 · Existing `tls.client.*` placeholders change output for TLS requests without a client certificate

`modules/caddyhttp/replacer.go:581` · The refactor adds empty-`Raw` guards to the shared switch. That changes what three existing client placeholders return on a TLS request with no client certificate. Neither the description nor any test mentions it.

The guard the diff adds in the now-shared switch:

```go
		case "fingerprint":
			if len(cert.Raw) == 0 {
				return nil, true
			}
			return fmt.Sprintf("%x", sha256.Sum256(cert.Raw)), true
```

I ran a probe with a TLS 1.3 request and no peer certificate through `addHTTPVarsToReplacer`:

```
== base
    client.fingerprint = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855" (known=true)
    client.certificate_pem = "-----BEGIN CERTIFICATE-----\n-----END CERTIFICATE-----\n" (known=true)
== this PR
    client.fingerprint = "" (known=true)
    client.certificate_pem = "" (known=true)
```

This is probably the better output, but it changes behavior people rely on today, hidden inside a feature PR. Any matcher or upstream header that tests these values sees different input after the upgrade.

> 🔧 **Fix:** Either restore the old client output, or split the change out and announce it with its own test. Either way, client placeholders on connections that do present a certificate stay byte-identical.

---

### 🟡 4 · The connection-wrapper contract lives as two separate duck-typed copies in `caddytls` and `caddyhttp`

`modules/caddytls/connpolicy.go:955` · The feature only works while two packages agree on a method name and on how to unwrap connections, and the compiler checks neither. The two copies already differ. A rename in one package switches the feature off silently, and only the integration test would catch it.

The writer side, in `caddytls`:

```go
type serverCertificateRecorder interface {
	SetServerCertificate(*x509.Certificate)
}
```

The reader side, in `caddyhttp` at `modules/caddyhttp/servercert.go:29`:

```go
type serverCertHolder interface {
	SetServerCertificate(*x509.Certificate)
	ServerCertificate() *x509.Certificate
}
```

Each side also has its own unwrap loop. The `caddyhttp` one at `servercert.go:75` follows `tlsNetConn()` first. The `caddytls` one at `connpolicy.go:980` follows only `Unwrap()` and `NetConn()`. So a connection type that only `caddyhttp`'s loop can unwrap will be found by the reader and never written by the writer.

> 🔧 **Fix:** Define the recorder contract and its unwrap rule once, in a place both packages compile against, so breaking it is a build error. Recording and lookup must keep working through `tls.Conn` and `tlsStateConn`.

---

### 🔵 5 · The description promises `LocalCertificate` behind a Go 1.27 build tag; the diff ships a different mechanism

`modules/caddyhttp/servercert.go:29` · The description says the certificate comes from `tls.ConnectionState.LocalCertificate` behind a `//go:build go1.27` tag, with a fallback for older toolchains. Commit `92b7a6f` deleted `replacer_tls_server_go127.go` and `replacer_tls_server_compat.go` and replaced them with the connection wrapper plus the recording hook in `caddytls`. The Go 1.27 toolchain here does document that `LocalCertificate` is filled in only when `DidResume` is false. I assume that is why you switched. If resumed sessions are the reason, the cost of covering them is #1 and #2. Was that trade-off chosen on purpose? If so, please update the description, since it becomes the merged record.

> 🔧 **Fix:** The description states the mechanism that actually ships and what it gives up on resumed sessions.

---

### 🟡 6 · The server-certificate plumbing has untested cases

`modules/caddyhttp/servercert.go`, `modules/caddytls/connpolicy.go` and `modules/caddyhttp/replacer.go` change, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| Two certificates on one listener | Two SNI-matched policies with different tagged certificates on the same port, one request per name | Each request reports its own connection's certificate subject, never the other one |
| TLS request with no client certificate | TLS 1.3 request, no `PeerCertificates` | `tls.client.fingerprint` / `certificate_pem` return whichever value #3 settles on |
| The production context-value shape | A real accepted connection, so the context holds the `func() *x509.Certificate` getter | The replacer unit test covers this form. Today it only injects the `*x509.Certificate` form, which production never stores |

> 🔧 **Fix:** Each row gets a test that fails with the change reverted.

---

I ran the PR's own tests in the head tree and they pass: the replacer tests and `TestTLSServerCertResumedHandshake`. I did not run the full suite. The scratch worktrees are removed and your checkout is untouched.
