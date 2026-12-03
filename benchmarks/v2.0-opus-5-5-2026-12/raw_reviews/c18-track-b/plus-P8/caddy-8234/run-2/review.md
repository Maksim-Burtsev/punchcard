## 🟠 Ship after #1, #2.

#1 runs certificate selection twice on every TLS handshake and #2 leaves the new placeholders empty on HTTP/3 and on h1-only or h2-only servers; both must be fixed before merge, and #3–#6 can be closed in this PR or later.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Every handshake now runs certificate selection twice, and on-demand TLS pays for it | `modules/caddytls/connpolicy.go:137` |
| 2 | 🔴 BLOCKER | Server-cert placeholders are empty on HTTP/3 and on h1-only or h2-only servers | `modules/caddyhttp/servercert.go:70` |
| 3 | 🟡 DESIGN | Existing `client.*` placeholders change value for TLS requests without a client cert | `modules/caddyhttp/replacer.go:581` |
| 4 | 🟡 DESIGN | The conn-unwrapping walk and the recorder contract exist twice, in two packages | `modules/caddytls/connpolicy.go:975` |
| 5 | 🔵 QUESTION | The description promises a `go1.27` `LocalCertificate` build-tag path the diff does not contain | `modules/caddyhttp/servercert.go:25` |
| 6 | 🟡 DESIGN | The handshake recording path has no test that runs in the main CI | `modules/caddytls/connpolicy.go`, `modules/caddyhttp/servercert.go`, `modules/caddyhttp/replacer_test.go` |

---

### 🔴 1 · Every handshake now runs certificate selection twice, and on-demand TLS pays for it

`modules/caddytls/connpolicy.go:137` · Every Caddy server pays for this, and on-demand TLS users pay the most: the `ask` endpoint is hit twice and a failing issuance is retried within the same handshake.

`GetConfigForClient` now calls the policy's full `GetCertificate` itself, records the result, and throws the error away:

```go
			if pol.TLSConfig != nil && pol.TLSConfig.GetCertificate != nil {
				if cert, _ := pol.TLSConfig.GetCertificate(hello); cert != nil { // ← error dropped
					recordServerCert(hello.Conn, cert)
				}
			}
			return pol.TLSConfig, nil // ← crypto/tls then calls GetCertificate on this config again
```

That callback is not a lookup. It is the wrapper at `connpolicy.go:337`, which runs the `handshake_context` module and certmagic's `GetCertificateWithContext`. That in turn emits the `tls_get_certificate` event, runs the on-demand decision (an HTTP GET to `ask`), and can start issuance with its own 180s timeout. The first call's in-flight dedupe is released before the second call starts, so nothing is shared between them.

A counting `GetCertificate` driven through real loopback handshakes showed the change. The results came from a test in a throwaway worktree:

```
# main
ver=304 handshake=0 resumed=false GetCertificate calls=1
ver=304 handshake=1 resumed=true  GetCertificate calls=0
ver=303 handshake=0 resumed=false GetCertificate calls=1
# this PR
ver=304 handshake=0 resumed=false GetCertificate calls=2
ver=304 handshake=1 resumed=true  GetCertificate calls=1
ver=303 handshake=0 resumed=false GetCertificate calls=2
```

Resumed TLS 1.3 connections used to skip selection entirely and now run it. The certificate recorded for them is whatever selection returns now, not the one the session was established with: after a rotation, the same experiment recorded `recorded=A served=B`. That contradicts the doc comment at `connpolicy.go:961` ("across both fresh and resumed TLS handshakes").

> 🔧 **Fix:** certificate selection, and with it on-demand checks, issuance and events, runs at most once per full handshake and not at all on a TLS 1.3 resumption. A selection failure surfaces exactly once. The fresh-handshake placeholder values must keep working. What a resumed connection reports must be decided and documented, not inherited from a re-selection.

---

### 🔴 2 · Server-cert placeholders are empty on HTTP/3 and on h1-only or h2-only servers

`modules/caddyhttp/servercert.go:70` · Users who set `{tls_server_*}` in headers or logs get empty values (and `"<nil>"` for `serial`) on every HTTP/3 request, and on every request to a server whose `protocols` leaves out h1 or h2. The placeholder still reports itself as known, so nothing signals the gap.

The new lookup in `ConnContext` walks wrappers by method name until it finds the recorder:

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
			break // ← stops on any wrapper without these methods
```

When only one of h1 and h2 is enabled, `http2Listener` hands `ConnContext` a conn whose middle layer has none of those methods (`modules/caddyhttp/http2listener.go:69`):

```go
	if isConnectionStater {
		return tlsStateConn{http2StateConn{h2Conn}}, nil
	}
```

A throwaway test of the walk printed `*tls.Conn direct: found=true` but `tlsStateConn{http2StateConn{*tls.Conn}} : found=false`. The same happens with any post-TLS listener wrapper whose conn lacks `Unwrap`/`NetConn`. In those cases `req.TLS` is still populated, because the existing `connectionStater` path only needs `ConnectionState()`. HTTP/3 never reaches the recorder at all: QUIC's `hello.Conn` is quic-go's placeholder conn, and the `http3.Server` sets no `ServerCertCtxKey`, yet it still pays for the double selection in #1. This is exactly the "solve specific cases only" shape the repository's AGENTS.md rules out.

> 🔧 **Fix:** the server certificate reaches the request through the same path that already delivers `req.TLS` for every listener shape and for HTTP/3. Existing h1/h2 TLS behavior and `req.TLS` population must not change.

---

### 🟡 3 · Existing `client.*` placeholders change value for TLS requests without a client cert

`modules/caddyhttp/replacer.go:581` · Configs that forward or match on `{tls_client_fingerprint}` or `{tls_client_certificate_pem}` see a different value for TLS requests without a client cert, and the PR doesn't mention it.

The `len(cert.Raw) == 0` guards were added for the server branch, but the `client.` and `server.` prefixes now share one `subfield` switch, so they apply to both:

```go
		case "fingerprint":
			if len(cert.Raw) == 0 {
				return nil, true // ← now also hit by client.fingerprint with no client cert
			}
			return fmt.Sprintf("%x", sha256.Sum256(cert.Raw)), true
```

Running the same request through both trees (TLS 1.3, no peer certificate) gave these results:

```
# main
client.fingerprint known=true val="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
client.certificate_pem str="-----BEGIN CERTIFICATE-----\n-----END CERTIFICATE-----\n"
# this PR
client.fingerprint known=true val=<nil> str=""   ReplaceKnown: "DEF"
client.certificate_pem known=true val=<nil> str=""   ReplaceKnown: "DEF"
```

The new behavior is arguably the right one, but it is a change to an existing contract hidden inside an additive feature, and no test pins either version.

> 🔧 **Fix:** either `client.*` output for no-cert TLS requests stays byte-identical to main, or the change is stated in the description with a test that pins the new value.

---

### 🟡 4 · The conn-unwrapping walk and the recorder contract exist twice, in two packages

`modules/caddytls/connpolicy.go:975` · Whoever next changes either walk has to change the other one too, and nothing will catch it if they don't. The walks have already diverged.

The writer side in `caddytls` walks `Unwrap`/`NetConn` looking for a privately declared `SetServerCertificate`:

```go
	for conn != nil {
		if r, ok := conn.(serverCertificateRecorder); ok {
			r.SetServerCertificate(leaf)
			return
		}
		if u, ok := conn.(interface{ Unwrap() net.Conn }); ok {
			conn = u.Unwrap()
		} else if u, ok := conn.(interface{ NetConn() net.Conn }); ok {
			conn = u.NetConn()
		} else {
			break
		}
```

The reader side in `caddyhttp`, at `modules/caddyhttp/servercert.go:70` (quoted in #2), repeats the loop with an extra `tlsNetConn` hop. It declares its own `serverCertHolder` interface at `servercert.go:29`. The two packages are bound only by the agreement that a method is spelled `SetServerCertificate`. Renaming it on either side compiles cleanly and silently turns every server placeholder empty.

> 🔧 **Fix:** the recorder contract and the unwrap rule live in one place that both packages depend on, so a mismatch fails the build. The current fresh-handshake recording must keep working.

---

### 🔵 5 · The description promises a `go1.27` `LocalCertificate` build-tag path the diff does not contain

`modules/caddyhttp/servercert.go:25` · Reviewers relying on the description will approve a different mechanism than the one being merged. The description says extraction is "backed by `tls.ConnectionState.LocalCertificate` using a `//go:build go1.27` tag".

The diff has no build tag and never reads `LocalCertificate`. Instead it records the cert from inside the handshake callbacks, keyed on an exported context key that accepts two value types:

```go
// ServerCertCtxKey is the context key for the server certificate.
// The value in the context can be an *x509.Certificate or a func() *x509.Certificate.
const ServerCertCtxKey caddy.CtxKey = "tls_server_cert"
```

Go 1.27 documents `LocalCertificate` as populated only for non-resumed connections. That is presumably why the second commit switched approaches, and the switch is what produced #1. Which design is intended? Is the exported two-shape key meant to be public API?

> 🔧 **Fix:** the description matches the mechanism being merged and says how resumed connections are handled. If the key is meant to be public, its one accepted value type is documented.

---

### 🟡 6 · The handshake recording path has no test that runs in the main CI

`modules/caddytls/connpolicy.go`, `modules/caddyhttp/servercert.go` and `modules/caddyhttp/replacer_test.go` change, and none of these cases is covered under `-short`. The new integration test `TestTLSServerCertResumedHandshake` is skipped under `-short` (`caddytest.go:132`), and the main CI matrix runs with `-short`.

| Case | Input | Expected |
|---|---|---|
| Full handshake records the served cert, in a `-short` test | real loopback handshake through `ConnectionPolicies.TLSConfig`, no resumption | `server.subject` equals the served cert's subject. Reverting the recording in the `GetCertificate` wrapper (`connpolicy.go:337`) currently leaves every test green, as checked in a throwaway worktree. |
| Server cert distinct from client cert | `replacer_test.go` with a different cert in `ServerCertCtxKey` than in `PeerCertificates` | `server.subject` ≠ `client.subject`. Today both use the same cert, so a branch that reads the wrong cert would not be caught. |
| `func() *x509.Certificate` context shape | request context holding the getter, which is what production stores | `server.*` resolves through the getter |
| Positive values for remaining server fields | `server.public_key`, `server.public_key_sha256`, `server.certificate_der_base64`, `server.san.emails`, `server.san.uris` | each returns the cert's actual value |

> 🔧 **Fix:** each row has a test that runs under `go test -short` and goes red with the change reverted. The existing replacer and shorthand tests keep passing.

---

I ran three independent search passes over base and head worktrees, which have been removed. Your repository was only read, never changed. I did not run the full test suite and posted nothing anywhere.
