9 findings (5 🔴 Important, 4 🟡 Nit):

1. 🔴 Important `modules/caddytls/connpolicy.go:137`: Every TLS handshake, resumed ones included, now runs certificate selection in GetConfigForClient, so a full handshake selects the certificate twice. The new block calls pol.TLSConfig.GetCertificate(hello) only to record the result, and any error is thrown away. With on-demand TLS this can hit the `ask` endpoint, run the permission check or even start issuance before crypto/tls has decided whether it needs a certificate. Fix: drop the eager call. Record the certificate only inside the standard GetCertificate wrapper, and for resumed sessions save the certificate in the session ticket (WrapSession/UnwrapSession) or look it up lazily when a placeholder is read.

   Failure scenario: On-demand TLS server, client resumes a session for a name with no cached cert → GetConfigForClient calls GetCertificate → ask endpoint hit or issuance blocks the resumed handshake, which did not need a cert at all. Every ordinary full handshake also does two certmagic lookups and two config copies instead of one.

2. 🔴 Important `modules/caddytls/connpolicy.go:138`: On a resumed handshake, the server-certificate placeholders show the certificate selected now, not the one the session was created with. The new code records whatever GetCertificate returns at resume time. After a renewal, a cert rotation or a change in selection, `{http.request.tls.server.*}` will name a certificate that was never presented on that connection. Fix: store the leaf (or its fingerprint) in the session state when the session is created and read it back on resumption.

   Failure scenario: Client gets a session ticket with cert A. Caddy renews to cert B. Client resumes → no certificate is sent on the wire, but server.fingerprint/serial report cert B.

3. 🔴 Important `modules/caddytls/connpolicy.go:139`: The certificate is recorded before the policy and handshake are final, and the GetCertificate error is ignored. If the later real GetCertificate call returns a different certificate, the earlier value can be left in place or replaced in an unexpected order. A failing call returns nil, so nothing is recorded and resumed connections get empty placeholders. Fix: record only from the certificate crypto/tls actually uses, inside the standard GetCertificate.

   Failure scenario: Handshake-context module or cert selection returns a different cert on the second call (for example a time-based or random issuer choice) → the recorded value briefly differs from the served cert. Or GetCertificate fails on resume → server placeholders are silently empty.

4. 🔴 Important `modules/caddyhttp/app.go:614`: Server-certificate placeholders are always empty for HTTP/3 requests. Only the TCP TLS listener is wrapped with tlsServerCertListener, and the QUIC path never puts ServerCertCtxKey into the context. req.TLS is set for HTTP/3, so getTLSServerCert returns nil, the dummy certificate is used, and the placeholders resolve to empty strings. Fix: put the selected certificate into the context in the HTTP/3 ConnContext too (for example from the quic.Conn or through a recorder keyed by connection), or document that HTTP/3 is not supported.

   Failure scenario: Client connects over h3 and a route uses `{http.request.tls.server.subject}` → empty string, while the same request over h2 returns the subject.

5. 🔴 Important `modules/caddyhttp/app.go:614`: Every TLS connection is now wrapped in tlsServerConn, so tls.Conn.NetConn() returns this wrapper instead of the original connection, such as *net.TCPConn or a proxy-protocol conn. Code that type-asserts the inner connection through NetConn(), whether here, in plugins or in listener wrappers placed after the `tls` placeholder, now fails the assertion. Only code that unwraps through Unwrap() still works. Fix: wrap only when needed, or have recordServerCert find the holder some other way (for example a map keyed by connection, or a context set in GetConfigForClient).

   Failure scenario: A plugin listener wrapper after `tls` does c.(*tls.Conn).NetConn().(*net.TCPConn) to set socket options → the assertion now fails because the inner conn is *tlsServerConn.

6. 🟡 Nit `modules/caddytls/connpolicy.go:970`: When certmagic returns a certificate with Leaf unset, the leaf is parsed with x509.ParseCertificate on every handshake, and in GetConfigForClient that happens twice. Parse errors are ignored without a log. Fix: parse once and cache it (set cert.Leaf), or log the parse failure.

   Failure scenario: Custom certificate loader returns tls.Certificate without Leaf → extra DER parsing on every handshake. A malformed leaf silently produces empty placeholders.

7. 🟡 Nit `modules/caddyhttp/servercert.go:72`: findServerCertHolder runs in ConnContext for every connection and walks the wrapper chain. It stops at any listener-wrapper conn that exposes none of tlsNetConn, Unwrap or NetConn. Wrappers placed after the `tls` placeholder that don't expose an unwrap method silently turn off the server-certificate placeholders. Fix: document the requirement, or attach the holder in a way that doesn't depend on unwrapping, such as a value set at Accept time.

   Failure scenario: listener_wrappers { tls; custom_wrapper } where custom_wrapper's conn lacks Unwrap/NetConn → ConnContext finds no holder → all server.* placeholders are empty.

8. 🟡 Nit `modules/caddyhttp/replacer.go:582`: This changes the existing client placeholders. With no client certificate, `{http.request.tls.client.fingerprint}`, `certificate_pem` and `certificate_der_base64` used to return values computed from the empty dummy certificate (the sha256 of empty input, a PEM block with no content, an empty string). They now return nil. That is arguably more correct, but it changes behavior for existing configs and logs, and no test or changelog entry covers it. Fix: add a test for the client-side case and mention it in the release notes.

   Failure scenario: Config compares `{http.request.tls.client.fingerprint}` against e3b0c442... (the sha256 of empty input) to detect 'no client cert' → it no longer matches after upgrade.

9. 🟡 Nit `caddytest/integration/tlsservercert_test.go:102`: The resumption integration test only covers a single policy whose certificate never changes. So it can't catch the extra lookup or the stale-certificate behavior on resumption, and it passes only because of the eager GetCertificate call in GetConfigForClient. Fix: once the eager call is removed, add tests for resumption after the certificate changes and for HTTP/3.

   Failure scenario: A regression where resumed sessions report a different certificate than the original one would not be caught.
