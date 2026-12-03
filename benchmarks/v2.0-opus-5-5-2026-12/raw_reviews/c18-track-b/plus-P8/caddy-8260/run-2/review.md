## 🟠 Ship after #1.

Finding #1 must be fixed before merge. When the client table fills up, HTTP/3 replies skip the proxy. #2–#5 are design debt in the same new file and can be fixed in this PR or soon after.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | A full client table sends replies around the proxy and scans 65536 entries per datagram | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:191` |
| 2 | 🟡 DESIGN | Any header from a USE upstream can reroute replies meant for some other client | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:211` |
| 3 | 🟡 DESIGN | The PROXY header uses up quic-go's 1452-byte read buffer, and large packets arrive silently cut short | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:130` |
| 4 | 🟡 DESIGN | Dropped datagrams leave no trace for the operator | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:150` |
| 5 | 🟡 DESIGN | The new UDP path and the extracted policy have untested branches | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go` |

---

### 🔴 1 · A full client table sends replies around the proxy and scans 65536 entries per datagram

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:191` · Once 65536 client addresses have been seen within 5 minutes, new proxied HTTP/3 clients get their handshake replies sent straight to the address in the header, not through the proxy.

`remember` silently declines to store a new client when the table is full:

```go
func (c *packetConn) remember(client *net.UDPAddr, proxy net.Addr) {
	key := peerKey(client)
	now := time.Now()
	c.mu.Lock()
	defer c.mu.Unlock()
	_, known := c.peers[key]
	if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL {
		for k, peer := range c.peers {          // ← runs for every unknown key while full, under c.mu
			if now.Sub(peer.lastSeen) > proxiedPeerTTL {
				delete(c.peers, k)
			}
		}
		c.lastPrune = now
	}
	if !known && len(c.peers) >= maxProxiedPeers {
		return                                  // ← client not stored...
	}
```

`process` reports the header's address anyway (`return n, client, true` at line 183). quic-go replies to that address, and `WriteTo` at line 212 finds no entry and writes directly to it. Most new QUIC connections use a new ephemeral client port, and entries live 5 minutes after the last datagram, so about 218 new client ports per second of ordinary traffic is enough to fill the table. The forged traffic the cap was meant to contain fills it too, and then Caddy sends handshake-sized packets to whatever addresses the forger chose.

A finder ran this on head. It filled the table, then read one proxied datagram and replied:

```
read n=2 src=203.0.113.99:7777 err=<nil>
reply for 203.0.113.99:7777 sent to 203.0.113.99:7777 (proxy is 10.0.0.1:40000)
map size 65536; 2000 new-key remembers took 880.226041ms (440.113µs each)
```

That scan runs on quic-go's single read loop and holds the lock `WriteTo` needs, so every connection's sends wait behind it. The new test pins the misroute as intended at `packetconnwrapper_test.go:204`:

```go
	if fake.out[0].addr.String() != testClient.String() {
		t.Fatalf("reply to an unremembered client went to %v", fake.out[0].addr)
	}
```

> 🔧 **Fix:** a proxied datagram is never reported under the header's address unless a reply to that address goes back through its proxy, and a full table costs bounded work per datagram; proxied clients already in the table keep routing through their proxy.

---

### 🟡 2 · Any header from a USE upstream can reroute replies meant for some other client

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:211` · A header that claims address V moves every reply addressed to V onto the sender's route, including replies for a client that connected directly.

The reply route lives in one table keyed only by the claimed client address, and `WriteTo` rewrites every destination it finds there:

```go
func (c *packetConn) WriteTo(p []byte, addr net.Addr) (int, error) {
	if udpAddr, ok := addr.(*net.UDPAddr); ok {
		c.mu.Lock()
		peer, ok := c.peers[peerKey(udpAddr)]   // ← keyed by claimed address only, no TTL check
		c.mu.Unlock()
		if ok {
			addr = peer.proxy
		}
	}
	return c.PacketConn.WriteTo(p, addr)
}
```

A finder ran this case. A direct datagram came from V=192.0.2.50:6000, then a USE-policy datagram from 198.51.100.9:5555 carried a header claiming V. The result was `reply for victim 192.0.2.50:6000 sent to 198.51.100.9:5555`. The description already says a spoofed proxy can claim any client identity. What it doesn't say is that the claim also takes over the reply path of an unrelated live connection. Each forged datagram renews the takeover for another 5 minutes. With `fallback_policy use` and no `allow` list, any host on the internet can do this. Two real proxies that report the same client `ip:port` also overwrite each other's entry.

> 🔧 **Fix:** a reply for a connection goes to the address that connection's datagrams actually came from, and no other sender's header can change that; proxied clients still reply through their proxy.

---

### 🟡 3 · The PROXY header uses up quic-go's 1452-byte read buffer, and large packets arrive silently cut short

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:130` · Client QUIC packets larger than about 1400 bytes (IPv6 header) or 1424 bytes (IPv4 header) reach quic-go truncated and fail decryption. This includes path-MTU probes.

The wrapper reads the header and payload into the buffer quic-go handed it:

```go
func (c *packetConn) ReadFrom(p []byte) (int, net.Addr, error) {
	for {
		n, addr, err := c.PacketConn.ReadFrom(p)   // ← p is quic-go's payload-sized buffer
```

quic-go sizes that buffer for a bare QUIC packet, in `basicConn.ReadPacket` at quic-go v0.63.0 `sys_conn.go:119`:

```go
	// The packet size should not exceed protocol.MaxPacketBufferSize bytes
	// If it does, we only read a truncated packet, which will then end up undecryptable
	buffer.Data = buffer.Data[:protocol.MaxPacketBufferSize]
```

A finder sent a 52-byte v6 header plus a 1420-byte payload over a real loopback socket through the wrapper. The result was `sent datagram 1472 bytes (payload 1420), read payload n=1400 src=[2001:db8::7]:4433 err=<nil>`. The kernel truncates without an error, `ParseUDPDatagram` still succeeds, and the wrapper hands on a truncated payload as if it were whole.

> 🔧 **Fix:** a datagram whose payload no longer fits once the header is accounted for is never delivered truncated; payloads up to quic-go's packet size still pass intact.

---

### 🟡 4 · Dropped datagrams leave no trace for the operator

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:150` · A wrong `allow` list, a proxy sending malformed headers, or REQUIRE in front of header-less traffic all make HTTP/3 go quiet, and nothing in Caddy says why.

Every rejection path in `process` returns `ok=false`, and `ReadFrom` simply loops to the next datagram:

```go
	policy, err := upstreamPolicy(upstream, c.wrapper.allow, c.wrapper.deny, c.wrapper.FallbackPolicy)
	if err != nil {
		return 0, nil, false            // ← policy error discarded
	}
```

The malformed-header, REJECT and REQUIRE branches at lines 158–167 do the same. `Provision` never takes `ctx.Logger()`, so the module has nowhere to report to. Browsers fall back to HTTP/2 when HTTP/3 fails, so this kind of misconfiguration can stay unnoticed indefinitely.

> 🔧 **Fix:** each drop reason (policy error, malformed header, REJECT, REQUIRE) is observable to the operator in a form that cannot flood the logs; accepted datagrams pay nothing extra.

---

### 🟡 5 · The new UDP path and the extracted policy have untested branches

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go` and `listenerwrapper.go` change, and no test reaches these cases. The test helper `wrapForTest` re-implements `Provision` rather than calling it.

| Case | Input | Expected |
|---|---|---|
| entries expire | entries with `lastSeen` older than `proxiedPeerTTL`, then `remember` a new client | stale entries are removed and the new client is stored |
| TCP-transport header | v1 `PROXY TCP4 …` or v2 TCPv4 header from an allowed proxy | reported from the header's client as `*net.UDPAddr` |
| deny wins over allow | `Allow 10.0.0.0/8`, `Deny 10.0.0.1/32`, header datagram from 10.0.0.1 | dropped by the UDP wrapper; REJECT from the TCP wrapper's policy |
| unix upstream trusted | `upstreamPolicy` with a `unix`/`unixgram` address and fallback REJECT | USE |
| `Provision` rejects bad CIDRs | `Allow: {"10.0.0.1"}` / `Deny: {"bogus"}` | `Provision` returns an error |
| reply to the 16-byte form | read a proxied datagram, then `WriteTo` the IPv4-mapped `::ffff:203.0.113.7`:4433 | the write goes to the proxy |

> 🔧 **Fix:** each row has a test that fails with the corresponding code reverted, and goes through `Provision` rather than a copy of it.

Out of scope, but worth knowing: once any packet conn wrapper is configured, quic-go no longer gets a `*net.UDPConn`. That turns off DF/path-MTU discovery, ECN and GSO for the whole listener. The cause is the wrapper plumbing in `listeners.go` (#7180), not this module. The reload limitation is already acknowledged in the description, so I haven't raised it as a finding.
