## 🟠 Ship after #1–#3.

Findings #1–#3 must be fixed before merge; #4 can follow in a later change or in this PR.

| # |  | What | Where |
|---|---|---|---|
| 1 | 🔴 BLOCKER | `ReadFrom` silently truncates proxied QUIC packets near `MaxPacketBufferSize` | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:130` |
| 2 | 🔴 BLOCKER | Full peer table misroutes proxied replies directly to the client | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` |
| 3 | 🔴 BLOCKER | Full peer table scans all 65,536 entries under `c.mu` on every unknown datagram | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:196` |
| 4 | 🟡 DESIGN | `PacketConnWrapper` leaves `Provision`, `SKIP` with a header, buffer forwarding, and address/TTL branches untested | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go` |

---

### 🔴 1 · `ReadFrom` silently truncates proxied QUIC packets near `MaxPacketBufferSize`

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:130` · Any proxied QUIC datagram whose PROXY header plus QUIC payload exceeds `len(p)` (1452 bytes from `quic-go`) is truncated by the OS socket before the header is stripped, handing `quic-go` an undecryptable packet.

Because `packetConn` does not implement `OOBCapablePacketConn`, `quic-go` wraps it in `basicConn`, whose `ReadPacket` in `quic-go@v0.63.0/sys_conn.go:117` calls `ReadFrom` with a buffer sized to `protocol.MaxPacketBufferSize` (1452 bytes):

```go
func (c *basicConn) ReadPacket() (receivedPacket, error) {
	buffer := getPacketBuffer()
	// The packet size should not exceed protocol.MaxPacketBufferSize bytes
	// If it does, we only read a truncated packet, which will then end up undecryptable
	buffer.Data = buffer.Data[:protocol.MaxPacketBufferSize]
	n, addr, err := c.ReadFrom(buffer.Data) // ← len(buffer.Data) == 1452
```

`packetConn.ReadFrom` at `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:130` passes `p` directly to the underlying socket read:

```go
func (c *packetConn) ReadFrom(p []byte) (int, net.Addr, error) {
	for {
		n, addr, err := c.PacketConn.ReadFrom(p) // ← kernel truncates datagram at 1452 bytes before header is stripped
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

A 1452-byte QUIC payload wrapped with a 28-byte IPv4 PROXY v2 header (or 52-byte IPv6 header, or TLVs) arrives on the wire at 1480+ bytes, and `ReadFrom(make([]byte, 1452))` over a real loopback UDP socket silently drops the trailing 28 bytes of payload (where the QUIC AEAD tag sits):

```text
PROBE_TRUNCATION: sent_payload=1452 wire_datagram=1480 read_n=1424 addr=203.0.113.7:4433
```

> 🔧 **Fix:** `ReadFrom` must read the wire datagram into enough space for the PROXY header plus up to `len(p)` payload bytes before stripping the header, so any proxied payload up to `len(p)` is delivered intact without writing past `len(p)`, while unproxied datagrams still work.

---

### 🔴 2 · Full peer table misroutes proxied replies directly to the client

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` · Once `c.peers` reaches `maxProxiedPeers` (65,536), new proxied datagrams are still handed to `quic-go` under the client's address even though no return route to the proxy was saved, so `WriteTo` sends QUIC replies directly to the client IP instead of the proxy.

At the end of `packetConn.process` in `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182`, the call to `remember` has no return value, so `process` always reports `client`:

```go
	c.remember(client, upstream)
	return n, client, true // ← still returns client even when remember dropped the entry
```

When the map is at capacity, `packetConn.remember` at `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:205` returns early without recording `upstream`:

```go
	if !known && len(c.peers) >= maxProxiedPeers {
		return // ← proxy route is not stored
	}
	c.peers[key] = proxiedPeer{proxy: proxy, lastSeen: now}
```

`packetConn.WriteTo` at `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:212` then misses `c.peers` and transmits directly to `addr` (`client`), which breaks new clients behind the proxy and lets spoofed `SourceAddr` headers trigger direct UDP replies from Caddy to arbitrary IPs:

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
	return c.PacketConn.WriteTo(p, addr) // ← sends directly to client when c.peers missed
}
```

Running `ReadFrom` followed by `WriteTo` once `c.peers` holds 65,536 entries confirms the reply bypasses the proxy:

```text
PROBE_MISROUTE: ReadFrom=(n=12, src=203.0.113.7:4433) WriteTo_dest=203.0.113.7:4433 (proxy=10.0.0.1:40000)
```

> 🔧 **Fix:** When a proxied client's return route cannot be stored, `ReadFrom` must not return the datagram under the client's address (drop it or evict an entry so `WriteTo` still routes through the proxy); replies to direct unproxied clients must still go directly to the client.

---

### 🔴 3 · Full peer table scans all 65,536 entries under `c.mu` on every unknown datagram

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:196` · Under a forged-source-address flood — the exact threat `maxProxiedPeers` exists to bound — every unknown datagram after the 65,536th triggers a full 65,536-entry map scan while holding `c.mu`, stalling both `ReadFrom` and every active connection's `WriteTo`.

In `packetConn.remember` at `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:196`, the left side of the `||` ignores `c.lastPrune`:

```go
	_, known := c.peers[key]
	if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL { // ← true on every unknown datagram while full
		for k, peer := range c.peers {
			if now.Sub(peer.lastSeen) > proxiedPeerTTL {
				delete(c.peers, k)
			}
		}
		c.lastPrune = now
	}
```

Because none of the 65,536 entries expire for 5 minutes (`proxiedPeerTTL`), each unknown datagram repeats the entire 65,536-entry scan under `c.mu`; in a probe on this machine, 200 unknown datagrams against a full table took 104.5 ms (~522 µs per packet):

```text
PROBE_SCAN: 200_unknown_when_full=104.483917ms per_packet=522.419µs
```

> 🔧 **Fix:** Once a prune pass has run without freeing space, unknown datagrams must be handled in O(1) until the prune interval elapses (or an O(1) eviction policy is used), while idle entries older than `proxiedPeerTTL` are still reclaimed.

---

### 🟡 4 · `PacketConnWrapper` leaves `Provision`, `SKIP` with a header, buffer forwarding, and address/TTL branches untested

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go` changes, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| `Provision` parses valid CIDRs and rejects invalid ones (`wrapForTest` bypasses `Provision`) | `PacketConnWrapper{Allow: []string{"10.0.0.0/8"}}` and `Allow: []string{"not-a-cidr"}` | valid config populates `allow`/`deny` and returns `nil`; invalid CIDR returns an error |
| `SKIP` leaves a PROXY header untouched (existing `SKIP` case only sends `plain`) | `FallbackPolicy: PolicySKIP` with a datagram carrying a PROXY v2 header | `ReadFrom` returns the raw datagram including the header bytes and the proxy address |
| `SetReadBuffer` and `SetWriteBuffer` through an `Unwrap()` chain and unsupported conn | wrapped conn implementing `Unwrap() net.PacketConn` over a buffer-capable conn, and a bare fake conn | buffer-capable conn receives the size; unsupported conn returns `errors.ErrUnsupported` |
| `header.SourceAddr` as `*net.TCPAddr` and non-UDP/TCP (`UNSPEC` / `*net.UnixAddr`) | PROXY v1/v2 TCP header and `UNSPEC` header from an allowed proxy | TCP source address is reported as `*net.UDPAddr` with replies routed to proxy; `UNSPEC` keeps the proxy address |
| TTL pruning in `remember` | peer entry with `lastSeen` older than `proxiedPeerTTL` and `lastPrune` older than `proxiedPeerTTL` | stale entry is deleted on the next `remember` call |
| `peerKey` IPv4-mapped IPv6 normalization | `ReadFrom` with IPv4 `203.0.113.7:4433`, `WriteTo` with `::ffff:203.0.113.7:4433` | `WriteTo` matches the remembered peer and routes to the proxy |

> 🔧 **Fix:** each row has a test that goes red with the change reverted; the existing packet conn wrapper tests keep passing.
