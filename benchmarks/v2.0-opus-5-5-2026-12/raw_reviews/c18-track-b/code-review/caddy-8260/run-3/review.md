I found 8 issues in `0e392c8...HEAD`, 4 of them important, all in `modules/caddyhttp/proxyprotocol/packetconnwrapper.go`. As instructed, nothing was verified after dedup. No CLAUDE.md files apply to the changed code, so there are no conventions findings.

8 findings (4 🔴 Important, 1 🟣 Pre-existing, 3 🟡 Nit):

1. 🔴 Important `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:130`: Full-size QUIC packets that arrive with a PROXY header get cut short and can't be decrypted. quic-go's basicConn.ReadPacket reads into a buffer capped at protocol.MaxPacketBufferSize (1452 bytes). The wrapper reads the header plus the payload into that same buffer, so the 28 to 52+ bytes of a v2 header eat into room meant for the QUIC packet. Fix: read into a larger internal buffer (MaxPacketBufferSize plus the largest header, including TLVs), strip the header, then copy the payload into p. Or document that proxies must lower their MTU.

   Failure scenario: A client probes the path MTU up to a 1452-byte QUIC packet. The LB prepends a 28-byte v2 IPv4 header, so the datagram is 1480 bytes. The kernel truncates it to 1452, the parsed payload is 1424 bytes, and quic-go drops it as undecryptable. MTU discovery stalls or the connection stalls.

2. 🔴 Important `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182`: A peer whose header the policy accepts can redirect replies meant for another client to itself. remember() maps a client address to whichever upstream claimed it last, and WriteTo sends all replies for that address to that upstream. Any peer the policy USEs (with fallback_policy USE, any internet host) can send a header naming a victim's IP:port and take over the victim's reply path. Fix: key the mapping on (proxy, client) and have WriteTo resolve the proxy for each connection, or at least don't overwrite an existing fresh entry that points at a different proxy.

   Failure scenario: fallback_policy USE. Client C (1.2.3.4:5000) is connected through LB A. An attacker sends a single datagram with a PROXY header whose source is 1.2.3.4:5000. All later server replies to C go to the attacker, and C's QUIC connection dies. The same misrouting happens without an attacker when two LBs relay clients with the same NATed IP:port.

3. 🔴 Important `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:205`: Once 65536 clients are remembered, replies to any new proxied client skip the proxy. When the map is full, remember() quietly does nothing, so WriteTo sends replies straight to the client address from the header. That breaks the connection and sends server traffic to whatever address the header named. Fix: when full, evict the oldest entry instead of skipping, or drop the datagram (return ok=false) rather than report an address you can't route back through.

   Failure scenario: A busy server sees more than 65536 distinct proxied clients within 5 minutes, or an allowed or USE-fallback peer floods forged source addresses. A new legitimate client sends an Initial through the LB. The server's Handshake goes directly to the client IP, the client never gets it (or gets it from an unexpected path), and the handshake fails.

4. 🔴 Important `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:198`: A full map of fresh entries makes every datagram from an unknown client scan all 65536 entries while holding the mutex. The prune condition `!known && len(c.peers) >= maxProxiedPeers` is true for every new key while all entries are under 5 minutes old, and nothing gets removed. That serializes the read loop and every WriteTo behind O(n) scans. Fix: rate-limit pruning (only run it when lastPrune is old) and evict a single entry when full, rather than running a full sweep for each datagram.

   Failure scenario: A peer under fallback_policy USE, or one in the allow list, sends 65536 forged sources and then keeps sending new ones. Each datagram costs a 65k-entry map walk under c.mu. HTTP/3 throughput collapses and WriteTo calls from all connections block.

5. 🟣 Pre-existing `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:95`: Changes to the proxy_protocol packet wrapper's allow, deny or fallback_policy don't take effect on a config reload. ListenQUIC (listeners.go ~467-481) only wraps the PacketConn inside listenerPool.LoadOrNew, so a reused pooled listener keeps the old packetConn, which points at the old PacketConnWrapper instance. Fix: have the wrapper look up its policy through an indirection that can be updated on reload, or key the QUIC listener pool on the wrapper config.

   Failure scenario: An operator removes a compromised LB's CIDR from allow and reloads. The listener on :443 is reused, so datagrams from that LB keep being treated as USE until a full restart.

6. 🟡 Nit `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:215`: WriteTo keeps using entries past their 5-minute TTL. The lookup ignores lastSeen, and pruning only runs from remember(), so a stale entry keeps routing replies to an old proxy until a later proxied datagram happens to trigger a prune. Fix: in WriteTo, treat entries with now.Sub(peer.lastSeen) > proxiedPeerTTL as missing.

   Failure scenario: A client reached the server through LB A, then 10 minutes later reaches it directly or through LB B with the same address. No new proxied traffic has triggered a prune, so replies still go to LB A.

7. 🟡 Nit `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:159`: Under USE (allowed upstreams), datagrams without a PROXY header are passed through as raw QUIC from the proxy's address. go-proxyproto's ParseUDPDatagram docs say a receiver configured for the PROXY protocol must drop these, not guess. Fix: decide whether USE should drop header-less datagrams over UDP, or document the lenient behavior; the test 'allowed upstream ... plain from 10.0.0.1' currently locks it in.

   Failure scenario: An allowed LB forwards a datagram without a header (misconfiguration or a partial rollout). Caddy treats the LB as the QUIC client, the connection is attributed to the LB's address, and replies are mixed with proxied traffic.

8. 🟡 Nit `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:177`: Headers that describe a TCP stream are accepted on UDP. v1 headers (TCP4/TCP6 only) and v2 headers with TransportProtocol TCPv4/TCPv6 are converted to UDP addresses and used, even though they can't legitimately describe a UDP flow. Fix: when the policy is USE, require header.TransportProtocol.IsDatagram() and drop or ignore anything else.

   Failure scenario: A misconfigured proxy sends v1 'PROXY TCP4 ...' lines on UDP. Caddy uses those addresses as QUIC client addresses and remembers them for reply routing.
