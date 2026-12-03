## 🟠 Ship after #1.

Finding #1 must be fixed before merge: once the client table fills, which can happen under ordinary load, replies skip the proxy and go straight to whatever address the header claimed. #2 to #4 can follow, ideally in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | A full client table sends replies around the proxy, to header-chosen addresses | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:205` |
| 2 | 🟡 DESIGN | The header bytes eat quic-go's fixed read buffer and large datagrams arrive silently truncated | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:169` |
| 3 | 🟡 DESIGN | The allow/deny/fallback config now lives in two copies that already disagree | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:78` |
| 4 | 🟡 DESIGN | The new wrapper's policy and mapping edges have no test | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go` |

---

### 🔴 1 · A full client table sends replies around the proxy, to header-chosen addresses

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:205` · When the table is full, a new client is still reported to QUIC with its header address, but no mapping is stored. Every reply on that connection then goes directly to that address and never reaches the proxy.

`remember` in `packetconnwrapper.go:205` refuses the new entry once there are 65536 entries:

```go
	if !known && len(c.peers) >= maxProxiedPeers {
		return // ← entry refused
	}
	c.peers[key] = proxiedPeer{proxy: proxy, lastSeen: now}
```

`process` at `packetconnwrapper.go:182` ignores that refusal and still hands the header address to quic-go:

```go
	c.remember(client, upstream)
	return n, client, true // ← reported even when not remembered
```

`WriteTo` at `packetconnwrapper.go:212` falls back to the raw address when there is no entry:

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
	return c.PacketConn.WriteTo(p, addr) // ← no entry: sent straight to the header's address
}
```

I ran a probe that filled 65536 peers through proxy `10.0.0.1:9999` and then sent one more header. It printed `reported src=203.0.113.7:4433; reply went to 203.0.113.7:4433 (proxy is 10.0.0.1:9999)`.

Every client connection uses a new address:port, and each entry lives 5 minutes. So a proxy that opens more than about 218 new connections per second, sustained, fills the table with no attacker involved. Clients beyond that point get replies from Caddy's own IP, which their NAT drops, so HTTP/3 fails for them.

An attacker can fill the table on purpose with one datagram per fake address, since the payload need not be valid QUIC. After that, Caddy sends handshake packets to any IP:port the attacker names, up to quic-go's 3x amplification limit.

There is also a CPU cost. While the table is full, every datagram from an unknown address runs the full 65536-entry prune loop inside `c.mu` (line 197), and `WriteTo` waits on the same lock. The probe measured about 445µs per datagram.

> 🔧 **Fix:** a datagram whose client mapping cannot be stored is never reported with the header address, so no reply ever leaves for an address that has no recorded proxy, and the cost per datagram stays bounded when the table is full. Mapped clients must keep routing through their proxy.

---

### 🟡 2 · The header bytes eat quic-go's fixed read buffer and large datagrams arrive silently truncated

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:169` · Clients whose QUIC packets are larger than 1452 bytes minus the header size have those packets cut short with no error. Decryption then fails and the packet is dropped without any log.

quic-go's `basicConn.ReadPacket` at `sys_conn.go:116` (quic-go v0.63.0) reads into a buffer sized for a bare QUIC packet:

```go
func (c *basicConn) ReadPacket() (receivedPacket, error) {
	buffer := getPacketBuffer()
	// The packet size should not exceed protocol.MaxPacketBufferSize bytes
	// If it does, we only read a truncated packet, which will then end up undecryptable
	buffer.Data = buffer.Data[:protocol.MaxPacketBufferSize]
```

The wrapper strips the header only after the kernel has already truncated the datagram, then passes the short payload on as if it were whole (`packetconnwrapper.go:169`):

```go
	n = copy(p, payload)
```

One run sent a 1452-byte payload behind a 28-byte IPv4 v2 header and got back `got n=1424 ... err=<nil>`. An IPv6 header is 52 bytes, and TLVs make it longer.

The visible effect is that clients' path-MTU probes and any oversized Initial are lost. Clients stay below the MTU they would reach without the proxy, and a client configured with a large Initial cannot complete the handshake.

> 🔧 **Fix:** a datagram that filled the read buffer is treated as truncated and is not passed on as a complete payload, and the MTU cost of the header is documented next to the `packet_conn_wrappers` docs. Datagrams that fit keep their current behaviour.

---

### 🟡 3 · The allow/deny/fallback config now lives in two copies that already disagree

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:78` · The next change to how `allow`, `deny` or `fallback_policy` is parsed or documented has to be made twice, and the two copies have already drifted.

The new `Provision` at `packetconnwrapper.go:78`:

```go
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)
		if err != nil {
			return err
		}
		pp.allow = append(pp.allow, ipnet)
	}
```

The existing `Provision` at `listenerwrapper.go:90`:

```go
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)
		if err != nil {
			return err
		}
		pp.allow = append(pp.allow, ipnet)
	}
```

The two `UnmarshalCaddyfile` bodies in `module.go` are also identical apart from `timeout`. The field docs already contradict each other: `listenerwrapper.go:62` says IGNORE uses the "address from PROXY header", while `packetconnwrapper.go:54` says IGNORE will "keep the proxy's address". The note that `fallback_policy` is documented with the wrong type in the generated docs was not carried over to the new module. The PR already shares the decision code through `upstreamPolicy`; the config and its parsing are the half that was not shared.

> 🔧 **Fix:** the allow/deny/fallback fields, their parsing into prefixes, their Caddyfile subdirectives and their docs have one home that both wrappers use. The TCP wrapper's `timeout` stays its own.

---

### 🟡 4 · The new wrapper's policy and mapping edges have no test

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go` and the extracted `upstreamPolicy` in `listenerwrapper.go` change behaviour. The finder applied mutations covering most of the rows below together, and the whole package still passed, so no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| deny overrides allow | `allow 10.0.0.0/8`, `deny 10.0.0.1/32`, header datagram from `10.0.0.1` | datagram dropped |
| v1 header / TCP family converted to UDP address | `PROXY TCP4 203.0.113.7 10.0.0.2 4433 443\r\n` + payload from an allowed proxy | `*net.UDPAddr` `203.0.113.7:4433` reported |
| IPv4-mapped key unmapping | `remember` with a 4-byte IP, `WriteTo` with the same IP in 16-byte form | reply goes to the proxy |
| idle entry pruned | an entry whose `lastSeen` is older than 5 minutes, then a datagram for another client | old entry gone; its replies go direct |
| buffer sizing reaches the socket through `Unwrap` | wrap a conn whose inner conn only implements `SetReadBuffer` | `SetReadBuffer` returns nil and reaches the inner conn; `SetWriteBuffer` returns `ErrUnsupported` |
| unixgram upstream is trusted | header datagram from `*net.UnixAddr{Net:"unixgram"}`, no allow list | header address reported |
| SKIP leaves headers alone | `fallback_policy SKIP`, a datagram *with* a header | the datagram comes through byte for byte, header included |

> 🔧 **Fix:** each row has a test that fails if that behaviour is reverted or mutated, and the four existing `TestPacketConnWrapper*` tests keep passing.

---

Two things not filed as findings:
- The config-reload behaviour of the shared QUIC listener is not raised, because the PR description already calls it out.
- Out of scope: `ListenQUIC` hands any wrapped conn to quic-go unchanged, so quic-go falls back to its basic UDP path (no ECN, GSO or DF bit) for every packet-conn wrapper. That predates this change; this module is just the first built-in wrapper to hit it.
