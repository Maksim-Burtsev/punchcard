8 findings, most severe first:

1. `modules/caddytls/connpolicy.go:137`: Every full TLS handshake now selects a certificate twice. getConfigForClient calls pol.TLSConfig.GetCertificate(hello) and throws away its error, and then crypto/tls calls the same GetCertificate again (that wrapper also records the cert, so recording happens twice too). Fix: drop the eager call. Record the cert only inside the GetCertificate wrapper, and handle resumption another way, for example by storing the cert identity in the session ticket (WrapSession/UnwrapSession) or by looking it up lazily.

   Failure scenario: With on-demand TLS, a ClientHello for a new name makes the eager call block on the `ask` endpoint and issuance. If that fails, the error is swallowed and the real GetCertificate call repeats the ask/issuance attempt. That doubles ask requests, rate-limit usage and handshake latency. A configured handshake_context module also runs twice, and certmagic selection runs twice on every handshake.

2. `modules/caddyhttp/app.go:614`: Every pre-TLS conn is now wrapped in tlsServerConn, which hides any methods the listener-wrapper conn had beyond net.Conn. hello.Conn becomes a tlsServerConn, so type assertions on hello.Conn stop matching. Fix: forward the optional interfaces (e.g. GetContext), or record the cert some other way (e.g. a map keyed by conn, or a side channel set from ConnContext) instead of wrapping the conn.

   Failure scenario: A layer4 listener wrapper sits before `tls`, and its layer4.Connection implements GetContext(). In caddytls/matchers.go:287, MatchServerNameRE asserts hello.Conn.(interface{ GetContext() context.Context }). The assertion now fails, so ctx stays nil, no replacer is found, and sni_regexp matchers that use placeholders behave differently or stop matching.

3. `modules/caddyhttp/servercert.go:70`: findServerCertHolder silently returns nil in some connection setups, so the server.* placeholders come out empty. It only walks Unwrap/NetConn/tlsNetConn. http2StateConn (and *http2Conn, which only embeds net.Conn) has none of these, and neither do most third-party listener-wrapper conns placed after `tls`. Fix: give http2Conn and http2StateConn Unwrap()/NetConn() methods, and document or handle wrappers after TLS (or key the cert by a different mechanism).

   Failure scenario: A server with protocols [h2] only (or h1 only) plus a listener wrapper after `tls` gets back tlsStateConn{http2StateConn{h2Conn}}. tlsNetConn() returns http2StateConn, which has no unwrap method, so the walk stops. The ServerCertCtxKey value is never set, and {http.request.tls.server.subject} renders empty.

4. `modules/caddyhttp/app.go:515`: The server.* placeholders never work over HTTP/3. The server cert is only recorded for TCP listeners, through tlsServerCertListener and the http.Server ConnContext. The QUIC/h3 path (server.go buildHTTP3Server) never sets ServerCertCtxKey. Fix: in the h3 ConnContext, set the value from quic.Conn.ConnectionState() (or the recorded cert), or document that these placeholders are TCP only.

   Failure scenario: A client connects over HTTP/3 to a server with the body "{http.request.tls.server.subject}". getTLSServerCert returns nil, the dummy empty cert is used, and the response is empty, while the same request over h2 returns the subject. Meanwhile the eager GetCertificate call in getConfigForClient still runs for the QUIC handshake, for no benefit.

5. `modules/caddytls/connpolicy.go:137`: For a resumed session, the recorded server cert is whatever certificate selection returns at resume time, not the cert the client actually authenticated. No certificate is sent on resumption, and the cert is re-selected in getConfigForClient. Fix: carry the original leaf (or its hash) in the session state via WrapSession/UnwrapSession, or treat resumed connections specially.

   Failure scenario: A cert is renewed or rotated (or the cert_selection policy changes after a config reload) between the original handshake and the resumption. {http.request.tls.server.fingerprint} then reports the new cert, even though the client validated the old one. That is wrong for auditing or pinning headers.

6. `modules/caddytls/connpolicy.go:968`: recordServerCert parses the DER leaf with x509.ParseCertificate on every handshake whenever tls.Certificate.Leaf is nil, and with the double selection it can parse twice per handshake. Parse errors are ignored without any log. Fix: cache the parsed leaf (e.g. set cert.Leaf once at load time) or record the *tls.Certificate and parse lazily only when a placeholder is evaluated.

   Failure scenario: Certs loaded through paths that leave Leaf nil pay a full X.509 parse on every handshake under high connection rates, even when no server.* placeholder is configured anywhere.

7. `modules/caddyhttp/replacer.go:482`: getTLSServerCert(req) runs on every TLS placeholder lookup, even for keys that are not server.* (version, client.*, resumed, and so on). It does two context lookups, and with the getter form it takes a mutex on every call. Fix: look up the server cert only inside the "server." branch of getTLSReplacement, for example by passing a lazy func.

   Failure scenario: Access logs or headers that use many {http.request.tls.*} placeholders now walk the context chain twice per placeholder and take the tlsServerConn mutex, adding overhead to every request.

8. `modules/caddyhttp/replacer.go:581`: This silently changes output for existing client.* placeholders when there is no client cert. client.fingerprint, client.certificate_pem and client.certificate_der_base64 used to return values computed from the empty dummy cert (sha256 of empty, an empty PEM block, ""). They now return nil. Fix: confirm the change is intended and mention it in the changelog, or limit the new nil checks to the server path.

   Failure scenario: On a request without an mTLS client cert, {http.request.tls.client.fingerprint} used to render "e3b0c442...b855" and now renders empty. Configs or log consumers that compared against the old value behave differently.
