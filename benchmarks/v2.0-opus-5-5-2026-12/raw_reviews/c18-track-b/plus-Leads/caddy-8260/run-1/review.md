## 🟠 Ship after #1.

#1 has to be fixed before merge. When the client table is full, replies to new clients skip the proxy, and every datagram from a new client rescans the whole table under a lock. #2 and #3 can follow in a later change, and #4 lists the tests still missing.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Once the client table is full, new clients' replies skip the proxy and every new-client datagram scans the whole table | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` |
| 2 | 🟡 DESIGN | Reply routing is keyed only by the client address the header claims, so one header can redirect another client's replies | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` |
| 3 | 🟡 DESIGN | The PROXY header uses up quic-go's fixed 1452-byte read buffer, so large client packets are silently cut short | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:132` |
| 4 | 🟡 DESIGN | The new wrapper's config, pruning and address paths have no test | `modules/caddyhttp/proxyprotocol/` |

---

### 🔴 1 · Once the client table is full, new clients' replies skip the proxy and every new-client datagram scans the whole table

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` · After 65,536 live client addresses, every new client's handshake fails, and the listener's only read loop slows to about 2,000 datagrams per second.

`remember` at `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` prunes whenever an unknown client arrives at the cap. It then refuses that client:

```go
	if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL {
		for k, peer := range c.peers {           // ← full 65,536-entry walk under c.mu, per new-client datagram
			if now.Sub(peer.lastSeen) > proxiedPeerTTL {
				delete(c.peers, k)
			}
		}
		c.lastPrune = now
	}
	if !known && len(c.peers) >= maxProxiedPeers {
		return                                   // ← client not remembered
	}
```

`WriteTo` at `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:212` only redirects addresses it finds in the map. A refused client's replies therefore go from Caddy's own socket straight to the address in the header:

```go
func (c *packetConn) WriteTo(p []byte, addr net.Addr) (int, error) {
	if udpAddr, ok := addr.(*net.UDPAddr); ok {
		c.mu.Lock()
		peer, ok := c.peers[peerKey(udpAddr)]   // ← miss → addr stays the client's, not the proxy's
```

A scratch test ran this with a full map, a real proxy socket and a real client socket. The client received the reply directly, `client got direct reply: n=5`, and the proxy got nothing (`proxy got reply: n=0 ... i/o timeout`). The direct reply also reveals Caddy's origin address to whatever address the header named. 2,000 `remember` calls on a full map took `460.076µs` each, all while holding the mutex that `WriteTo` also needs.

The description says the cap stops forged sources from growing the table. It also says UDP sources can be forged, so a flood can fill the table on purpose, and a busy proxy can fill it without anyone trying.

> 🔧 **Fix:** A full table must never send a proxied client's reply anywhere but its proxy. Admitting or refusing a client at the cap must cost a bounded amount per datagram, not a full-table walk. Existing entries must keep routing back to their proxy.

---

### 🟡 2 · Reply routing is keyed only by the client address the header claims, so one header can redirect another client's replies

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` · Any accepted header that names a live client's ip:port takes over where that client's replies go, until the entry has been idle for 5 minutes.

`process` at `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` records whichever upstream sent the latest header for a client address:

```go
	c.remember(client, upstream)
	return n, client, true
```

The key comes only from the client address in the header (`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:208`), so the newest entry wins:

```go
	c.peers[key] = proxiedPeer{proxy: proxy, lastSeen: now}
```

Over TCP, a spoofed header only changes the address on the attacker's own connection. Here it rewrites routing state that every other connection's `WriteTo` reads. A scratch test with `fallback_policy use` showed this: one forged datagram naming a victim's address made Caddy send the victim's reply to the attacker (`attacker got "reply-for-victim"`, and the victim timed out). The same applies between two allowed proxies, and to any sender that spoofs an allowed proxy's IP.

The reverse also happens. A datagram without a header does not clear the entry. A client that was once relayed and then talks to Caddy directly is reported with its direct address, but its replies still go to the proxy (`proxy got "reply"`, `client got "" ... i/o timeout`).

> 🔧 **Fix:** A header must not be able to change where replies go for a client that another upstream already relayed, or that is talking to Caddy directly. A client that stays behind one proxy must keep getting its replies through that proxy.

---

### 🟡 3 · The PROXY header uses up quic-go's fixed 1452-byte read buffer, so large client packets are silently cut short

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:132` · A client datagram larger than 1452 bytes minus the header size reaches quic-go with its end missing, and quic-go drops it as undecryptable.

quic-go's `basicConn.ReadPacket` (quic-go v0.63.0 `sys_conn.go`) passes a buffer capped at `MaxPacketBufferSize = 1452`. It also advertises 1452 to peers as the largest UDP payload it accepts:

```go
	// The packet size should not exceed protocol.MaxPacketBufferSize bytes
	// If it does, we only read a truncated packet, which will then end up undecryptable
	buffer.Data = buffer.Data[:protocol.MaxPacketBufferSize]
	n, addr, err := c.ReadFrom(buffer.Data)
```

The wrapper's `ReadFrom` at `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:132` reads the proxy's datagram, header included, into that same buffer, and strips the header only afterwards:

```go
		n, addr, err := c.PacketConn.ReadFrom(p)
```

In a scratch run, a 1,452-byte payload behind a 28-byte v2 header was 1,480 bytes on the wire. It came back as `read n=1424 ... err=<nil>`. A v2 header takes 28 bytes for IPv4 and 52 for IPv6, plus any TLVs. Anything that fills the advertised size is silently lost: client path-MTU probes, or a client set to a large initial packet size.

> 🔧 **Fix:** Either every client datagram up to the payload size quic-go advertises reaches quic-go whole, or truncation is detected and reported. Normal 1200-byte handshake packets must keep working.

---

### 🟡 4 · The new wrapper's config, pruning and address paths have no test

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go` and `module.go` change. The test helper builds prefixes with `netip.MustParsePrefix`, so it never runs `Provision`. In a scratch run, ten mutations of these paths left the package tests green, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| Invalid CIDR in config | `PacketConnWrapper{Deny: []string{"10.0.0.0/33"}}.Provision(ctx)` | non-nil error |
| Bad Caddyfile option | `fallback_policy bogus`, `fallback_policy` with no argument, an unknown subdirective, `proxy_protocol foo` | each returns an error |
| Deny inside an allow range | `allow 10.0.0.0/8`, `deny 10.0.0.1/32`, a header datagram from 10.0.0.1 | dropped |
| Stale entries are pruned | an entry with `lastSeen` older than 5 minutes, then a new client at the cap | stale entry removed, new client remembered, `WriteTo` to the stale client no longer redirected |
| IPv4-mapped reply address | remember 203.0.113.7:4433, then `WriteTo` to `[::ffff:203.0.113.7]:4433` | the write goes to the proxy |
| TCP-family header | v2 header with `TCPv4` transport from an allowed proxy | `ReadFrom` reports a `*net.UDPAddr` client, and replies go to the proxy |
| SKIP leaves headers in place | a datagram with a header under `fallback_policy skip` | payload still starts with the header bytes |
| Socket buffer pass-through | wrap a `*net.UDPConn` (directly or through `Unwrap`) and call `SetReadBuffer` | returns nil; `ErrUnsupported` when nothing in the chain supports it |
| Refactored TCP policy | `ListenerWrapper` with overlapping allow and deny lists, or a unix upstream | the denied host is rejected; unix gets USE |

> 🔧 **Fix:** Each row needs a test that fails with the change reverted, and the four existing packet conn tests must keep passing.

---

Out of scope, but worth knowing:
- Reloads keep the first config's wrappers. The description already notes this, and it comes from `ListenQUIC`'s pooled listener, not from this change.
- Configuring any packet conn wrapper turns off quic-go's `*net.UDPConn` features: path-MTU discovery, ECN, GSO, and choosing the reply's source address. That comes from `listeners.go:466` and predates this change; this module is just the first one to trigger it.
