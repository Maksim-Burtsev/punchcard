## 🟠 Ship after #1–#3.

Findings #1, #2, and #3 must be fixed before merge: full-size QUIC packets are silently truncated by the PROXY header prefix, a full peer table stalls the shared listener on every unknown datagram, and unremembered proxied clients receive direct UDP replies bypassing the proxy; #4 can follow in the same PR or right after.

| # |  | What | Where |
|---|---|---|---|
| 1 | 🔴 BLOCKER | `ReadFrom` truncates full-size QUIC packets by the PROXY header length | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:130` |
| 2 | 🔴 BLOCKER | Full peer table triggers an O(65,536) scan under `c.mu` on every unknown datagram | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:191` |
| 3 | 🔴 BLOCKER | Unremembered proxied clients are still accepted and replied to directly, bypassing the proxy | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` |
| 4 | 🟡 DESIGN | Provision, buffer sizing, SKIP with a header, TTL expiry, and non-UDP header sources have no test | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go` |

---

### 🔴 1 · `ReadFrom` truncates full-size QUIC packets by the PROXY header length

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:130` · HTTP/3 clients sending QUIC packets near `quic-go`'s advertised `MaxUDPPayloadSize` (1452 bytes) lose the trailing bytes of every packet, including the AEAD tag, so `quic-go` drops them as undecryptable.

`packetConn.ReadFrom` reads the raw datagram — PROXY header plus payload — directly into the caller's slice `p` at `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:130`:

```go
func (c *packetConn) ReadFrom(p []byte) (int, net.Addr, error) {
	for {
		n, addr, err := c.PacketConn.ReadFrom(p) // ← OS truncates datagram to len(p) before header is stripped
		if err != nil {
			return n, addr, err
		}
		n, src, ok := c.process(p[:n], addr)
		if ok {
			return n, src, nil
		}
	}
}
```

Its consumer in `quic-go` (`github.com/quic-go/quic-go@v0.63.0/sys_conn.go:117`) allocates a buffer of exactly `protocol.MaxPacketBufferSize` (1452 bytes, which `quic-go` also advertises to clients as `MaxUDPPayloadSize` at `connection.go:336`):

```go
func (c *basicConn) ReadPacket() (receivedPacket, error) {
	buffer := getPacketBuffer()
	// The packet size should not exceed protocol.MaxPacketBufferSize bytes
	// If it does, we only read a truncated packet, which will then end up undecryptable
	buffer.Data = buffer.Data[:protocol.MaxPacketBufferSize] // ← 1452 bytes
	n, addr, err := c.ReadFrom(buffer.Data)
```

With a 28-byte IPv4 PROXY v2 header (or 52 bytes for IPv6, plus any TLVs), any QUIC payload above 1424 bytes (1400 on IPv6) arrives as a datagram larger than 1452 bytes; running a 1452-byte payload through `PacketConnWrapper` over a real loopback `*net.UDPConn` with a 1452-byte read buffer reproduces the silent 28-byte loss:

```text
PROBE_TRUNC: sent_payload=1452 datagram=1480 read_n=1424 addr=203.0.113.7:4433
```

> 🔧 **Fix:** a datagram whose stripped payload fits in the caller's buffer must be delivered intact without losing trailing bytes to the PROXY header prefix, while datagrams whose payload exceeds the buffer still truncate as standard UDP reads do.

---

### 🔴 2 · Full peer table triggers an O(65,536) scan under `c.mu` on every unknown datagram

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:191` · Once the table fills with 65,536 unexpired entries, every subsequent unknown-client datagram scans the entire map while holding `c.mu`, stalling both `ReadFrom` and `WriteTo` for all active HTTP/3 clients on the listener.

`packetConn.remember` at `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:191` enters the prune loop whenever `!known && len(c.peers) >= maxProxiedPeers`, regardless of how recently the table was pruned:

```go
func (c *packetConn) remember(client *net.UDPAddr, proxy net.Addr) {
	key := peerKey(client)
	now := time.Now()
	c.mu.Lock()
	defer c.mu.Unlock()
	_, known := c.peers[key]
	if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL { // ← true on every unknown packet while full
		for k, peer := range c.peers { // ← scans all 65,536 entries under c.mu
			if now.Sub(peer.lastSeen) > proxiedPeerTTL {
				delete(c.peers, k)
			}
		}
		c.lastPrune = now
	}
	if !known && len(c.peers) >= maxProxiedPeers {
		return
	}
	c.peers[key] = proxiedPeer{proxy: proxy, lastSeen: now}
}
```

Because `c.mu` also guards every outgoing packet in `packetConn.WriteTo` at `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:212`, the forged-source-address flood that `maxProxiedPeers` is meant to bound locks out active clients on every packet:

```go
func (c *packetConn) WriteTo(p []byte, addr net.Addr) (int, error) {
	if udpAddr, ok := addr.(*net.UDPAddr); ok {
		c.mu.Lock() // ← blocked behind every 65,536-entry scan in remember()
		peer, ok := c.peers[peerKey(udpAddr)]
		c.mu.Unlock()
		if ok {
			addr = peer.proxy
		}
	}
	return c.PacketConn.WriteTo(p, addr)
}
```

Measured against `packetConn.remember` filled with 65,536 fresh entries, 100 unknown packets spend 613 µs per packet holding `c.mu`, meaning ~1,600 forged datagrams per second saturates a core and starves the listener:

```text
PROBE_SCAN: 100 unknown packets at full table took 61.346333ms (613.463µs/pkt)
```

> 🔧 **Fix:** once the peer table is full of unexpired entries, handling an unknown client datagram must stay O(1) and must not re-scan the table or block active clients' reads and writes on every packet, while idle entries still expire after the TTL.

---

### 🔴 3 · Unremembered proxied clients are still accepted and replied to directly, bypassing the proxy

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` · When the peer table is full, Caddy still delivers the proxied datagram to `quic-go` with the header's client address and then transmits QUIC replies directly from its backend socket to that IP instead of the proxy, enabling UDP reflection to arbitrary forged IPs even under `REQUIRE`.

`packetConn.process` at `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` calls `remember` without checking whether the mapping was stored, and returns `client` as the peer address:

```go
	c.remember(client, upstream) // ← silently returns without storing when len(c.peers) >= maxProxiedPeers
	return n, client, true       // ← delivers forged/untracked client address to quic-go anyway
}
```

When `quic-go` replies to `client`, `packetConn.WriteTo` at `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:212` misses `c.peers` and falls through to sending directly to `addr`:

```go
func (c *packetConn) WriteTo(p []byte, addr net.Addr) (int, error) {
	if udpAddr, ok := addr.(*net.UDPAddr); ok {
		c.mu.Lock()
		peer, ok := c.peers[peerKey(udpAddr)]
		c.mu.Unlock()
		if ok {
			addr = peer.proxy
		}
	}
	return c.PacketConn.WriteTo(p, addr) // ← sends directly to unverified client IP when peers missed
}
```

Running `ReadFrom` followed by `WriteTo` on a full table with `FallbackPolicy: PolicyREQUIRE` confirms the reply bypasses the proxy and goes straight to the client address from the PROXY header:

```text
PROBE_LEAK: ReadFrom=(n=4, src=203.0.113.7:4433) -> WriteTo went to 203.0.113.7:4433 (proxy is 10.0.0.1:40000)
```

> 🔧 **Fix:** a datagram whose client address cannot be tracked back to its proxy must not be delivered with that client address as the peer (so replies never bypass the proxy to an unverified IP), while direct non-proxied clients under permissive policies keep receiving direct replies.

---

### 🟡 4 · Provision, buffer sizing, SKIP with a header, TTL expiry, and non-UDP header sources have no test

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go` adds these branches and no test reaches them (`wrapForTest` populates `allow`/`deny` directly instead of calling `Provision`, and the `SKIP` subtest sends a headerless datagram):

| Case | Input | Expected |
|---|---|---|
| `SKIP` policy with a PROXY header | `FallbackPolicy: PolicySKIP` and a datagram prefixed with a valid PROXY v2 header | raw bytes including the PROXY header are returned untouched with the proxy's address |
| `PacketConnWrapper.Provision` | valid `Allow`/`Deny` CIDRs and an invalid CIDR string | valid CIDRs populate `allow`/`deny`; invalid CIDR returns an error |
| `SetReadBuffer` / `SetWriteBuffer` and `underlying` | conn wrapped through `Unwrap() net.PacketConn` over a buffer-sizing conn, and a conn without buffer setters | delegates through the `Unwrap` chain on the first; returns `errors.ErrUnsupported` on the second |
| Idle peer expiry (`proxiedPeerTTL`) | remembered client entry older than 5 minutes followed by a prune trigger | expired entry is deleted from `peers` |
| Non-UDP `header.SourceAddr` arms | PROXY v1 or TCPv4 header (`*net.TCPAddr`), and a `PROXY` command with `UNSPEC` (`SourceAddr == nil`) | `*net.TCPAddr` converts to `*net.UDPAddr` and is remembered; `default` keeps `upstream` without remembering |

> 🔧 **Fix:** each row has a test that goes red with the corresponding branch reverted; the existing packet conn wrapper and adapt tests keep passing.
