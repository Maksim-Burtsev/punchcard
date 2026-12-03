## 🟠 Ship after #1.

Fix #1 before merging: once the client table is full, replies stop going back through the proxy and every datagram slows the listener. #2–#5 can be fixed in this PR or tracked separately.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | A full client table sends replies past the proxy and scans 65536 entries per datagram under the lock | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` |
| 2 | 🟡 DESIGN | Replies are routed by the header's client address alone, so one sender can take over another client's replies | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:212` |
| 3 | 🟡 DESIGN | The PROXY header uses up part of quic-go's 1452-byte read buffer, so the largest client packets arrive cut off and are dropped silently | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:130` |
| 4 | 🟡 DESIGN | The allow/deny/policy config is copied from the TCP wrapper instead of shared | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` |
| 5 | 🟡 DESIGN | Several policy arms and the table's lifecycle have no test | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go` |

---

### 🔴 1 · A full client table sends replies past the proxy and scans 65536 entries per datagram under the lock

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` · Once 65536 client addresses are live, every new HTTP/3 client behind the proxy fails its handshake without any error, and the whole listener slows down.

The key is the client's address and port, so every new QUIC connection takes a fresh entry. A busy site behind one L4 proxy can reach 65536 within the 5-minute TTL. This is the overflow branch of `remember` at `packetconnwrapper.go:197`:

```go
	if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL {
		for k, peer := range c.peers {  // ← full map: every unknown client walks all 65536 entries, under c.mu
			if now.Sub(peer.lastSeen) > proxiedPeerTTL {
				delete(c.peers, k)
			}
		}
		c.lastPrune = now
	}
	if !known && len(c.peers) >= maxProxiedPeers {
		return                          // ← client not stored, but process() still reports it as the source
	}
```

quic-go then replies to the address it was given. `WriteTo` at `packetconnwrapper.go:212` finds no entry and sends directly to whatever address the header named:

```go
func (c *packetConn) WriteTo(p []byte, addr net.Addr) (int, error) {
	if udpAddr, ok := addr.(*net.UDPAddr); ok {
		c.mu.Lock()                     // ← same lock the scan above holds
		peer, ok := c.peers[peerKey(udpAddr)]
		c.mu.Unlock()
		if ok {
			addr = peer.proxy
		}
	}
	return c.PacketConn.WriteTo(p, addr) // ← no entry: Initial/Retry/reset go straight to the header address
}
```

Two finders reproduced this independently with a fake conn. With the map full, the reply for a new client went to `192.0.2.99:443` instead of the proxy at `10.0.0.1:40000`. 1000 datagrams from unknown clients took 553 ms (about 0.55 ms each), and every `WriteTo` was blocked behind those scans. A sender that is allowed to use headers can also fill the table on purpose. After that, Caddy sends handshake packets to any address that sender names in a header.

> 🔧 **Fix:** A datagram is never reported under an address that `WriteTo` cannot route back to its proxy. When the table is full, drop the datagram or report the proxy's address instead. Handling a full table must not cost a scan of the whole table per datagram. Clients that are already remembered keep working.

---

### 🟡 2 · Replies are routed by the header's client address alone, so one sender can take over another client's replies

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:212` · A direct client, or a client that came through another proxy, can have its replies sent to whichever sender last claimed its address in a header.

The table key at `packetconnwrapper.go:186` is built only from the claimed client address. It does not include which proxy sent the datagram, or whether the datagram was proxied at all:

```go
func peerKey(addr *net.UDPAddr) netip.AddrPort {
	ap := addr.AddrPort()
	return netip.AddrPortFrom(ap.Addr().Unmap(), ap.Port())  // ← proxy identity not part of the key
}
```

`remember` runs on a header that has only been parsed, before quic-go has checked that the packet is valid. A finder's probe did this: an allowed upstream sent one datagram claiming `203.0.113.50:5555`, and the next reply to the direct client at that address went to `198.18.0.1:9999`, the upstream that made the claim. With two allowed proxies, whichever one claims an address last receives the replies for the other proxy's client. Under `fallback_policy use`, any sender on the internet can do this.

> 🔧 **Fix:** A header from one upstream must not change where replies go for a connection that arrived directly or through a different upstream. Replies for a client seen through only one proxy still go to that proxy.

---

### 🟡 3 · The PROXY header uses up part of quic-go's 1452-byte read buffer, so the largest client packets arrive cut off and are dropped silently

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:130` · Clients that send QUIC datagrams larger than about 1424 bytes (IPv4) or 1400 bytes (IPv6) have those packets lost behind the proxy. This includes clients configured with a large initial packet size, whose handshakes can never complete.

The wrapper reads into whatever buffer the caller passes in, at `packetconnwrapper.go:130`:

```go
func (c *packetConn) ReadFrom(p []byte) (int, net.Addr, error) {
	for {
		n, addr, err := c.PacketConn.ReadFrom(p)  // ← p is quic-go's buffer; header + payload must both fit
```

Because the wrapped conn is not a `*net.UDPConn`, quic-go falls back to `basicConn`, which gives each read a fixed 1452-byte buffer (`quic-go@v0.63.0/sys_conn.go:121`):

```go
	// The packet size should not exceed protocol.MaxPacketBufferSize bytes
	// If it does, we only read a truncated packet, which will then end up undecryptable
	buffer.Data = buffer.Data[:protocol.MaxPacketBufferSize]
```

A finder sent a 1452-byte payload with a v2 header (a 1480-byte datagram) over loopback. The read returned `n 1424 203.0.113.7:4433 <nil>`: a shortened payload and no error. quic-go cannot decrypt that and drops it.

> 🔧 **Fix:** A datagram that does not fit in the caller's buffer once the header is counted is detected and handled explicitly, never passed on as a cut-off payload. Every datagram that fits today is still delivered whole.

---

### 🟡 4 · The allow/deny/policy config is copied from the TCP wrapper instead of shared

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` · The next change to how `proxy_protocol` reads `allow`/`deny` (for example `private_ranges` or bare IPs) has to be made twice, and the TCP and UDP wrappers will drift apart if it isn't.

The new `Provision` at `packetconnwrapper.go:77`:

```go
func (pp *PacketConnWrapper) Provision(ctx caddy.Context) error {
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)
```

The existing one at `listenerwrapper.go:89`:

```go
func (pp *ListenerWrapper) Provision(ctx caddy.Context) error {
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)
```

The same is true of `UnmarshalCaddyfile`: the new one at `module.go:89` copies the one at `module.go:42` line for line, minus `timeout`. The PR already shares the policy decision through `upstreamPolicy`. Parsing the same config is the half that is still copied.

> 🔧 **Fix:** Parsing and provisioning of `allow`, `deny` and `fallback_policy` live in one place used by both wrappers. The TCP wrapper's Caddyfile syntax and JSON stay unchanged.

---

### 🟡 5 · Several policy arms and the table's lifecycle have no test

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go` and the refactored `listenerwrapper.go` change, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| SKIP with a header present | `FallbackPolicy: SKIP`, datagram carrying a v2 header | header bytes delivered untouched, source is the proxy |
| deny wins over allow | allow `10.0.0.0/8`, deny `10.0.0.66/32`, header from 10.0.0.66 | datagram dropped |
| TCP-family header source | v2 header with TCPv4 transport (or v1 `PROXY TCP4`) under USE | source reported as `*net.UDPAddr` client; reply goes to the proxy |
| UNSPEC/unix-family header | v2 header with no IP source under USE | delivered with the upstream address |
| TTL expiry | entry with `lastSeen` older than 5 minutes, then a new client | stale entry evicted; replies to the expired client no longer go to the proxy |
| client moves to another proxy | same client through proxy A, then B | `WriteTo` goes to B |
| buffer sizing forwarded | wrapper around a conn whose `Unwrap` chain reaches a `*net.UDPConn` | `SetReadBuffer`/`SetWriteBuffer` return nil and reach the socket |
| bad config refused | `Allow: ["not-a-cidr"]`; Caddyfile `fallback_policy bogus`, unknown subdirective, same-line arg | `Provision`/`UnmarshalCaddyfile` return an error |

> 🔧 **Fix:** Each row has a test that fails when its branch is reverted. The existing policy, reply-routing and cap tests keep passing.

---

Out of scope, but worth knowing: whenever any packet conn wrapper is configured, quic-go loses DF/PMTUD, ECN, GSO and packet-info. That comes from #7180's wrapper path in `ListenQUIC`, not from this module, though this is the first built-in module that switches it on.
