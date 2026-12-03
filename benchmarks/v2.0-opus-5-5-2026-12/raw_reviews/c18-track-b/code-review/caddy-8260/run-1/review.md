8 findings (4 🔴 Important, 1 🟣 Pre-existing, 3 🟡 Nit):

1. 🔴 Important `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:196`: Once the peer map is full, every datagram from a client that is not already in the map scans all 65536 entries while holding the mutex. In `remember`, the `!known && len(c.peers) >= maxProxiedPeers` branch of the prune condition runs the full loop on every call, not once per TTL. If the entries are all fresh, nothing gets deleted, so the next new client scans the whole map again. Fix: rate-limit the full-map prune too (for example, only when `now.Sub(c.lastPrune)` passes a small interval), or evict the oldest entries with an LRU.

   Failure scenario: An allowed proxy (or any host, when fallback is USE) sends datagrams with 65536+ distinct source addresses in their headers. After that, each new-client datagram costs an O(65536) map walk under `c.mu`. That `WriteTo` also takes `c.mu`, so the read loop and every reply write slow down: CPU denial of service on HTTP/3.

2. 🔴 Important `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182`: Any sender whose header is trusted can redirect the server's replies for an arbitrary client address to itself. In `process`, the header's SourceAddr is stored in the shared `peers` map with no check that the address is actually reached through that proxy. Datagrams the same client sends directly never clear the entry. Fix: never apply the reply rewrite to addresses that also arrive directly (clear the entry when a datagram comes from that address without a header), and document or warn that fallback_policy USE without an allow list lets anyone hijack replies.

   Failure scenario: With `fallback_policy use` and no allow list, an attacker sends one datagram whose PROXY header claims SourceAddr = 198.51.100.5:4433, the address of a real HTTP/3 client connecting directly. From then on, `WriteTo` sends every QUIC packet for that client to the attacker for at least 5 minutes, which breaks the victim's connection.

3. 🔴 Important `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:214`: Reply routing does not respect the 5-minute TTL. `WriteTo` uses any map entry it finds without checking `lastSeen`. Entries are only pruned inside `remember`, which runs only when a new proxied datagram arrives. Fix: in `WriteTo`, ignore (and delete) entries where `now.Sub(peer.lastSeen) > proxiedPeerTTL`.

   Failure scenario: Client X is seen through proxy P, then proxied traffic stops (for example, the proxy is removed from the path). Hours later, replies to X are still sent to P because no further `remember` call ever prunes the entry.

4. 🔴 Important `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:200`: When the map is full, replies to a new proxied client go straight to the client's real address instead of through the proxy. `remember` returns without storing the entry, but `process` still reports the header's client address to quic-go. Fix: when the client can't be remembered, return the upstream (proxy) address or drop the datagram, so quic-go never gets an address that writes can't reach.

   Failure scenario: The map holds 65536 fresh entries. A new legitimate client arrives through the proxy, and quic-go sees the client's address. `WriteTo` finds no mapping and sends the handshake reply directly to the client, which drops it or can't be reached (NAT or firewall). The handshake fails.

5. 🟣 Pre-existing `listeners.go:477`: Config reloads don't take effect for the PROXY protocol packet wrapper. `ListenQUIC` applies the wrappers only inside `listenerPool.LoadOrNew`, so a reload that changes allow, deny or fallback_policy on the same address keeps using the old wrapper. This PR adds the first wrapper whose config matters for security, so this now has real impact. Fix: make the wrapper's policy swappable, or include the wrapper config in the listener key, so a reload applies the new policy.

   Failure scenario: An admin reloads to remove a compromised proxy range from `allow` or add it to `deny`. The HTTP/3 socket keeps trusting headers from that range until the process restarts.

6. 🟡 Nit `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:172`: With fallback IGNORE, or with a LOCAL command, the reported address is the proxy's, but the proxy's address may itself be a key in `peers`. If an earlier header claimed the proxy's address as its source, replies to the proxy get rewritten to some other host. Fix: skip rewriting when the target address is a known upstream, or don't let a header's source equal its upstream.

   Failure scenario: Proxy A at 10.0.0.1:40000 is allowed. Another allowed proxy B sends a header with SourceAddr 10.0.0.1:40000. Later replies meant for A (for its LOCAL health checks, for example) are sent to B.

7. 🟡 Nit `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:49`: The FallbackPolicy doc comment says the policy applies when the "downstream IP address" is not in Allow or Deny. The policy actually applies to the upstream (the proxy that sent the datagram), as `upstreamPolicy` shows. This comment feeds the generated JSON docs and may mislead users. Fix: say "upstream (proxy) IP address".

   Failure scenario: A user reads the docs, puts client ranges in allow/deny instead of proxy ranges, and the policy is applied to the wrong addresses.

8. 🟡 Nit `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:117`: `packetConn` doesn't expose `Unwrap() net.PacketConn`, even though its own `underlying` helper relies on that chain. Another packet conn wrapper stacked on top of this one can't reach the real socket for buffer sizing or other optimizations. Fix: add `func (c *packetConn) Unwrap() net.PacketConn { return c.PacketConn }`. Check first that nothing would then bypass the PROXY stripping by unwrapping.

   Failure scenario: proxy_protocol is configured with a second wrapper listed after it. The outer wrapper's SetReadBuffer passthrough stops at `packetConn` and returns ErrUnsupported, so quic-go logs buffer-size warnings and runs with small socket buffers.
