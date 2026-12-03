## 🟠 Ship after #1, #2.

Findings #1 and #2 are both in the new `GetConfigForClient` hook and must be fixed before merge. They make every TLS handshake select its certificate twice, swallow handshake errors, and report the wrong certificate on resumed connections. #3–#6 can follow.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | The extra `GetCertificate` call runs certificate selection twice per handshake and swallows the first error | `modules/caddytls/connpolicy.go:137` |
| 2 | 🔴 BLOCKER | Resumed connections report a freshly selected certificate, not the one the session was authenticated with | `modules/caddytls/connpolicy.go:137` |
| 3 | 🟡 DESIGN | Finding the certificate by walking connection wrappers leaves `server.*` silently empty on HTTP/3 and behind post-TLS listener wrappers | `modules/caddyhttp/servercert.go:70` |
| 4 | 🔵 QUESTION | The description promises a `LocalCertificate` design that the diff does not contain | `modules/caddyhttp/app.go:515` |
| 5 | 🟡 DESIGN | Merging the client and server paths silently changes existing `client.*` output | `modules/caddyhttp/replacer.go:581` |
| 6 | 🟡 DESIGN | The new connection plumbing and server branch have tests that cannot tell server from client | `modules/caddyhttp/replacer_test.go`, `modules/caddytls/connpolicy.go`, `modules/caddyhttp/servercert.go` |

---

### 🔴 1 · The extra `GetCertificate` call runs certificate selection twice per handshake and swallows the first error

`modules/caddytls/connpolicy.go:137` · Every TLS handshake on every Caddy server (HTTP/1, HTTP/2 and HTTP/3) now runs certmagic's whole selection path twice. Any first-attempt failure is dropped without a trace.

The diff adds this to the policy picker in `ConnectionPolicies.TLSConfig` at `modules/caddytls/connpolicy.go:137`:

```go
if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
	if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil { // ← full selection, error discarded
		recordServerCert(hello.Conn, cert)
	}
}
return pol.TLSConfig, nil // ← crypto/tls then calls GetCertificate on this config again
```

`pol.TLSConfig.GetCertificate` is not a lookup. It is the wrapper in `buildStandardTLSConfig`, which runs the handshake-context module and then `cfg.GetCertificateWithContext`. In certmagic that call emits the `tls_get_certificate` event, queries external cert managers, and for on-demand TLS calls the `ask` permission endpoint and can start an issuance with its own 180-second timeout.

A loopback experiment with a counting `GetCertificate` behind `ConnectionPolicies.TLSConfig` gave these call counts per full handshake:

| TLS version | Base | This PR |
|---|---|---|
| 1.2 | 1 | 2 |
| 1.3 | 1 | 2 |

A second experiment made odd-numbered calls fail. Base aborts that handshake with `transient`. This PR completes it with no error, because the second call succeeds and the first error is gone.

For on-demand TLS, this means two `ask` queries for every denied name, and up to two back-to-back issuance attempts when issuance fails. That is traced from the certmagic source, not run.

> 🔧 **Fix:** Certificate selection runs exactly once per handshake, and an error from it still aborts the handshake. Policy selection, `Drop`, and the existing fresh-handshake behavior stay unchanged.

---

### 🔴 2 · Resumed connections report a freshly selected certificate, not the one the session was authenticated with

`modules/caddytls/connpolicy.go:137` · After a certificate renewal or rotation, `{http.request.tls.server.*}` on a resumed connection describes a certificate that client never received. Anything logging or forwarding it records a false fact.

The same block from #1 is the only thing that records a certificate on a TLS 1.3 resumption, because crypto/tls skips `GetCertificate` when the PSK is accepted. On TLS 1.2, `GetCertificate` runs before the resumption check, so the wrapper at `connpolicy.go:337` records a fresh selection too. Its doc comment at `modules/caddytls/connpolicy.go:959` promises more than either path delivers:

```go
// recordServerCert records the leaf server certificate on the underlying connection
// if it implements serverCertificateRecorder, allowing Caddy to track the selected
// certificate for placeholders across both fresh and resumed TLS handshakes.
```

One experiment issued a ticket under cert A and switched the served cert to B before resuming. It printed `ver=303 resumed=true recorded=B clientPeerCN=A` and `ver=304 resumed=true recorded=B clientPeerCN=A`. The certificate that really authenticated a resumed session lives in the session state, and the diff never reads it. It re-derives the value instead, so the copy goes stale exactly when certificates change. The first-call `hello` also still carries the outer config, which has none of the policy's version or cipher limits. On resumption, that selection is the only one that runs.

> 🔧 **Fix:** On a resumed connection, `server.*` reports either the certificate the original session was authenticated with or nothing, never a fresh selection. Fresh handshakes keep reporting the certificate actually sent.

---

### 🟡 3 · Finding the certificate by walking connection wrappers leaves `server.*` silently empty on HTTP/3 and behind post-TLS listener wrappers

`modules/caddyhttp/servercert.go:70` · The same site gives real values over HTTP/1 and HTTP/2 but empty values over HTTP/3, or once a listener wrapper sits after `tls`. The placeholder still counts as known, so nobody is told.

The certificate reaches the request only if `ConnContext` can walk from the served connection back to the `tlsServerConn`. The walk in `findServerCertHolder` at `modules/caddyhttp/servercert.go:70`:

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
			break // ← any wrapper without these methods ends the search
		}
	}
	return nil
}
```

When a listener wrapper after `tls` returns its own connection, `http2Listener` hands back `tlsStateConn{conn}` or `tlsStateConn{http2StateConn{h2Conn}}`. Neither the wrapper nor `http2Conn` exposes `Unwrap` or `NetConn`; grep finds `Unwrap() net.Conn` only on `tlsServerConn`. A direct run of `findServerCertHolder` on those chains printed `holder found=false`.

HTTP/3 never goes through `tlsServerCertListener` at all, and its `ConnContext` receives a `*quic.Conn`. A request with `req.TLS` set and no context value printed `server.fingerprint => "" known=true` and `server.serial => "<nil>" known=true`.

The codebase already carries connection state to handlers through `r.TLS` and `tlsConnectionStateFuncCtxKey`, which work through these wrappers. This adds a second channel that does not.

> 🔧 **Fix:** `server.*` resolves on every transport Caddy serves TLS on, or is documented and unknown where it cannot. The h1/h2 path keeps returning the selected certificate.

---

### 🔵 4 · The description promises a `LocalCertificate` design that the diff does not contain

`modules/caddyhttp/app.go:515` · Reviewers approving from the description would be approving a different mechanism from the one that ships.

The description says server-certificate extraction "is backed by `tls.ConnectionState.LocalCertificate` using a `//go:build go1.27` tag". Neither appears in the diff; grep for both prints nothing. The diff ships a connection wrapper read through a new context key at `modules/caddyhttp/app.go:515`:

```go
if holder := findServerCertHolder(c); holder != nil {
	ctx = context.WithValue(ctx, ServerCertCtxKey, holder.ServerCertificate)
}
```

The Go 1.27 toolchain here does have `LocalCertificate`, populated only on non-resumed handshakes. It would arrive on `r.TLS` for every transport without the wrapper walk from #3. The hook behind #1 and #2 exists only to cover resumption. Which design is intended, and is the exported `ServerCertCtxKey`, with its two accepted value shapes, meant to be public API?

> 🔧 **Fix:** The description and the code describe the same mechanism, and the choice made for resumed connections is stated.

---

### 🟡 5 · Merging the client and server paths silently changes existing `client.*` output

`modules/caddyhttp/replacer.go:581` · Existing configs that read `client.fingerprint` or `client.certificate_pem` on TLS requests without a client certificate now get different values, and the description does not mention it.

The merged switch in `getTLSReplacement` at `modules/caddyhttp/replacer.go:581` adds guards that also apply to the client branch's empty placeholder certificate:

```go
case "fingerprint":
	if len(cert.Raw) == 0 {
		return nil, true // ← new for client.* too
	}
	return fmt.Sprintf("%x", sha256.Sum256(cert.Raw)), true
```

On a TLS request with no client certificate, base printed `client.fingerprint => "e3b0c442…b855"` and `client.certificate_pem => "-----BEGIN CERTIFICATE-----\n-----END CERTIFICATE-----\n"`. This PR prints `""` for both, while `client.serial` still prints `"<nil>"`. A refactor that unifies the two paths and a behavior change for existing users now share one diff, and no test pins either the old or the new value.

> 🔧 **Fix:** Existing `client.*` output is either unchanged or changed on purpose, with the change stated and pinned by a test; the server path's empty-certificate behavior stays as intended.

---

### 🟡 6 · The new connection plumbing and server branch have tests that cannot tell server from client

`modules/caddyhttp/replacer_test.go`, `modules/caddytls/connpolicy.go` and `modules/caddyhttp/servercert.go` change. The unit test puts the same certificate in as both peer and server certificate, and the server `certificate_pem` case expects `string(clientCert)`. If the server branch read the peer certificate, every assertion would still pass. No test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| server branch reads the server certificate, not the peer's | different certs in `req.TLS.PeerCertificates` and `ServerCertCtxKey` | `server.subject` and `server.fingerprint` match the server cert |
| the production `func() *x509.Certificate` value shape | context value set to a getter, as `app.go:516` does | placeholders resolve from the getter's certificate |
| wrapper walk through a post-TLS listener wrapper | `tlsStateConn{wrapperConn{*tls.Conn over tlsServerConn}}` | `findServerCertHolder` finds the holder, or the gap is asserted and documented |
| HTTP/3 request | h3 request to a site using `{http.request.tls.server.subject}` | same subject as over h1/h2, or a documented unknown |
| unused fields | `server.public_key`, `server.public_key_sha256`, `server.certificate_der_base64` | values from the server certificate |

> 🔧 **Fix:** Each row has a test that goes red when the server path is broken or reverted, and the existing client-placeholder tests keep passing.

---

I ran no project test suite. The integration test `TestTLSServerCertResumedHandshake` was run on its own and passes on head. It goes red when the `GetConfigForClient` hook is removed, but not when the recording call in `buildStandardTLSConfig` is removed, because the hook already records the same certificate on every full handshake.
