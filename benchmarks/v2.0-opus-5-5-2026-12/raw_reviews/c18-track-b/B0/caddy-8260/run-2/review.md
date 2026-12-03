## 🟠 Ship after #1.

Finding #1 has to be fixed before merge: once the reply table fills up, Caddy sends QUIC replies straight to client addresses instead of through the proxy. #2–#4 change how the wrapper routes and reads datagrams and should be fixed in this PR; #5 and #6 can follow.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | When the client table is full, replies skip the proxy and go straight to the client | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` |
| 2 | 🟡 DESIGN | Any datagram with a header can take over another live client's reply path | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:191` |
| 3 | 🟡 DESIGN | A full table scans all 65536 entries under the lock on every new-client datagram | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` |
| 4 | 🟡 DESIGN | The PROXY header uses up quic-go's read buffer, so full-size QUIC packets arrive truncated | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:158` |
| 5 | 🟡 DESIGN | Parsing for allow, deny and fallback_policy now exists twice | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` |
| 6 | 🟡 DESIGN | The packet conn wrapper's provisioning, pruning and edge cases have no test | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go` |

---

### 🔴 1 · When the client table is full, replies skip the proxy and go straight to the client

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` · New clients behind a busy proxy can't finish a handshake, and Caddy starts sending QUIC packets from its own socket to any address a header names.

`process` always hands quic-go the client address from the header, whether or not `remember` actually stored a return route for it:

```go
	c.remember(client, upstream)
	return n, client, true   // ← client address reported even when remember() refused it
```

When the table is at its cap, `remember` refuses the new entry without telling anyone, at `packetconnwrapper.go:205`:

```go
	if !known && len(c.peers) >= maxProxiedPeers {
		return   // ← nobody learns this client has no return route
	}
```

`WriteTo` then finds no entry and writes to the client address directly, at `packetconnwrapper.go:213`:

```go
	if udpAddr, ok := addr.(*net.UDPAddr); ok {
		c.mu.Lock()
		peer, ok := c.peers[peerKey(udpAddr)]
		c.mu.Unlock()
		if ok {   // ← miss: addr stays the client's address
			addr = peer.proxy
		}
	}
	return c.PacketConn.WriteTo(p, addr)
```

Two finders ran this case independently. With 65536 fresh entries, a new client 1.2.3.4:5555 arriving through proxy 10.0.0.1 had its reply written to `1.2.3.4:5555` directly. Every new client address:port seen within five minutes counts toward the cap. A busy proxy can fill the table with legitimate traffic, and a forged header can fill it on purpose. Once it is full, the client gets a reply from an IP it never contacted, which also reveals the origin server's address. The cap was added so forged addresses couldn't grow the table, but at the cap the wrapper fails open instead of refusing.

> 🔧 **Fix:** the wrapper must never report a header address whose return route it hasn't recorded. A client that can't be tracked is either dropped or reported under the proxy's address. Clients that are already tracked keep routing through their proxy.

---

### 🟡 2 · Any datagram with a header can take over another live client's reply path

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:191` · The return route is keyed by the client address alone and the last write wins, so whichever upstream last claimed an address gets every reply quic-go sends to it.

`remember` keys the table by the header's client address and overwrites the proxy. It does this before quic-go has even looked at the payload:

```go
func (c *packetConn) remember(client *net.UDPAddr, proxy net.Addr) {
	key := peerKey(client)   // ← client address only; the proxy isn't part of the key
	...
	c.peers[key] = proxiedPeer{proxy: proxy, lastSeen: now}   // ← last writer wins
}
```

The finders demonstrated three cases:
- **Hostile upstream under `fallback_policy use`:** host 6.6.6.6 sent one junk datagram whose header named 1.2.3.4:5555. The next reply for 1.2.3.4:5555 went to `6.6.6.6:1`.
- **Two allowed proxies:** proxies 10.0.0.1 and 10.0.0.9 both relayed a client at 203.0.113.7:4433. Replies for the first proxy's connection went to `10.0.0.9:40000`.
- **Direct clients:** the PR keeps them supported alongside proxied ones, and they can be taken over the same way.

The redirect happens below QUIC, so quic-go never sees an address change and never runs its path validation. The PR description warns that a forged header can set `{client_ip}`. It doesn't mention that a forged header can also move another connection's replies.

> 🔧 **Fix:** the return path should be bound to the proxy the client's traffic actually came through, so a header from a different upstream can't move it. One proxy relaying one client must keep working exactly as now.

---

### 🟡 3 · A full table scans all 65536 entries under the lock on every new-client datagram

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` · Once the table is full, each datagram from an unknown client stalls the listener's only read loop and blocks every `WriteTo`.

The prune condition in `remember` bypasses its own rate limit whenever the table is full:

```go
	if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL {   // ← full table: prune on every call
		for k, peer := range c.peers {
```

The finders measured about 450µs per new-client datagram on a full table with fresh entries, with `c.mu` held throughout. quic-go reads from a single loop, and every connection's `WriteTo` waits on the same mutex. That caps one HTTP/3 listener at roughly 2,200 new-client datagrams per second before all of its traffic stalls. The cap was meant to stop growth from forged addresses; instead, reaching it makes every forged address expensive.

> 🔧 **Fix:** the cost of a datagram must not depend on how full the table is, and stale entries must still be removed within the TTL.

---

### 🟡 4 · The PROXY header uses up quic-go's read buffer, so full-size QUIC packets arrive truncated

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:158` · A client packet longer than about 1424 bytes (IPv4) or 1400 bytes (IPv6) reaches QUIC cut short, fails decryption and is dropped without any error.

The wrapper parses the header out of whatever `ReadFrom` put into the caller's buffer:

```go
	header, payload, err := goproxy.ParseUDPDatagram(p)
```

Because the wrapper isn't a `*net.UDPConn`, quic-go uses its basic conn, whose buffer is exactly one maximum QUIC packet, at `quic-go@v0.63.0/sys_conn.go:121`:

```go
	buffer.Data = buffer.Data[:protocol.MaxPacketBufferSize]   // ← 1452, with no room for the header
```

The server also advertises 1452 as its `max_udp_payload_size`, so clients are allowed to send packets that size. I ran the PR's own test helpers with a 1452-byte payload behind a v2 header, read into a 1452-byte buffer the way quic-go does:

```
datagram on wire=1480 bytes, payload sent=1452, payload handed to quic-go=1424 from 203.0.113.7:4433 err=<nil>
```

Clients' MTU probes above that size are lost, and a client that sends large packets without probing first loses them.

> 🔧 **Fix:** a datagram carrying a PROXY header must reach QUIC whole for any payload up to the size the server advertises. Datagrams without a header keep their current path.

---

### 🟡 5 · Parsing for allow, deny and fallback_policy now exists twice

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` · Any change to how `allow`, `deny` or `fallback_policy` are written now has to be made twice, and the two wrappers drift apart the first time one copy is missed.

The diff moved the policy decision into the shared `upstreamPolicy`. It copied the CIDR provisioning loop from `ListenerWrapper.Provision` (`listenerwrapper.go:89`) into `PacketConnWrapper.Provision`, unchanged:

```go
func (pp *PacketConnWrapper) Provision(ctx caddy.Context) error {
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)
```

`PacketConnWrapper.UnmarshalCaddyfile` at `module.go:89` also copies the `allow`/`deny`/`fallback_policy` branches of the listener wrapper's parser. For example, a bare IP like `allow 10.0.0.1` fails to provision in both wrappers. Fixing that, or any similar syntax change, means editing both copies.

> 🔧 **Fix:** the two wrappers share one definition of the allow, deny and fallback settings and one parser for them; both modules' JSON and Caddyfile syntax stay as they are.

---

### 🟡 6 · The packet conn wrapper's provisioning, pruning and edge cases have no test

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go`, `module.go` and `listenerwrapper.go` change, and no test reaches these cases. A finder applied five behavior-changing mutations at once and the package's tests still passed: a no-op `Provision`, a prune that never deletes, `peerKey` without `Unmap`, a dropped `*net.TCPAddr` case, and a `SetReadBuffer` that returns nil.

| Case | Input | Expected |
|---|---|---|
| `Provision` parses CIDRs (the test helper parses them itself and never calls `Provision`) | `Allow: ["10.0.0.0/33"]`, then a valid `Allow: ["10.0.0.0/8"]` | an error for the first; for the second, a header datagram from 10.0.0.1 is reported under its client address |
| TTL pruning | an entry with `lastSeen` 6 minutes old, then a new client | the stale entry is removed and the new one kept |
| a v1 header / TCP source address | `PROXY TCP4 203.0.113.7 …` from 10.0.0.1 with `allow 10.0.0.0/8` | reported as `*net.UDPAddr` 203.0.113.7:4433, and replies go to the proxy |
| IPv4-mapped client in a v6 header | source `::ffff:203.0.113.7:4433`, then `WriteTo(203.0.113.7:4433)` | the reply goes to the proxy |
| deny wins over allow | `allow 10.0.0.0/8`, `deny 10.0.0.1/32`, datagrams with and without a header | only the datagram without a header is delivered |
| explicit `fallback_policy use` / `reject` with no allow or deny list | a datagram with a header and one without | USE reports the client address; REJECT delivers only the datagram without a header |
| buffer sizing through the Unwrap chain | wrap a real `*net.UDPConn`; wrap the fake conn | nil for the real socket; `errors.ErrUnsupported` for the fake |
| Caddyfile errors | `bogus 1`, `fallback_policy` with no argument, `fallback_policy nope`, `proxy_protocol arg` | each returns a parse error |
| `upstreamPolicy` on the TCP listener path | a `*net.UnixAddr`, a deny match, an allow match, an unmatched IP | USE, REJECT, USE, the fallback |

> 🔧 **Fix:** each row has a test that fails with the corresponding code reverted or mutated.

Out of scope, but worth a look: as the PR notes, `ListenQUIC` builds the wrapper chain once per address, so changes to `allow`, `deny` or `fallback_policy` don't take effect on reload. That behavior predates this change, but this is the first wrapper whose settings are security-sensitive.
