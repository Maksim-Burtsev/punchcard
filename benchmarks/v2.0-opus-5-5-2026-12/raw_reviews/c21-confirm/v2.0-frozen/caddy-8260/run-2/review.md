## 🟠 Ship after #1, #2.

Findings #1 and #2 must be fixed before merge. Both come from how the new client-to-proxy reply map trusts and bounds what datagrams claim. #3 and #4 can be closed in this PR or a follow-up.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Any header that passes the policy can redirect a different client's replies | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` |
| 2 | 🔴 BLOCKER | A full reply map fails open: new clients are accepted but answered outside the proxy, and each refusal scans the whole map under the write lock | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` |
| 3 | 🟡 DESIGN | The allow/deny/fallback configuration now lives in two modules | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:78` |
| 4 | 🟡 DESIGN | Provision, buffer passthrough, pruning and the unix trust path have no test | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go` |

---

### 🔴 1 · Any header that passes the policy can redirect a different client's replies

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` · An HTTP/3 client can have its connection taken away by a datagram it never sent. This includes clients that connect directly with no proxy in between.

`process` writes the header's claimed client into the shared map before QUIC has checked a single byte of the payload:

```go
	c.remember(client, upstream)
	return n, client, true
```

The key is the client address alone, so the most recent claim wins regardless of which upstream made it. `WriteTo` then applies the map to every write on the listener, not only to proxied flows:

```go
func (c *packetConn) WriteTo(p []byte, addr net.Addr) (int, error) {
	if udpAddr, ok := addr.(*net.UDPAddr); ok {
		c.mu.Lock()
		peer, ok := c.peers[peerKey(udpAddr)] // ← any client address, proxied or direct
		c.mu.Unlock()
		if ok {
			addr = peer.proxy // ← whoever claimed it last
		}
	}
	return c.PacketConn.WriteTo(p, addr)
}
```

With `fallback_policy USE`, which this PR documents as a supported setting, any host on the internet can redirect a client. It sends one garbage datagram whose header names the victim's address. From then on, quic-go's writes to that victim go to the sender. A pass-1 probe showed this: before the forged datagram, the reply went to `10.0.0.1:7000`; after it, `203.0.113.66:1`. The same probe showed a directly connected client's replies redirected too. With only an allow list, an allowed proxy, or anyone spoofing its source, can move a live client to the wrong proxy and kill the connection.

The PR description warns that a spoofed proxy can *claim* any client address. That only affects the sender's own `{client_ip}`. Taking over another client's replies is a new consequence that the description does not mention.

> 🔧 **Fix:** a header can only set reply routing for traffic from the upstream that sent it. Once a client is mapped, a claim from a different upstream must not overwrite it, and writes to addresses that never arrived through a proxy must go out unchanged. Clients behind the legitimate proxy must still get replies through it.

---

### 🔴 2 · A full reply map fails open: new clients are accepted but answered outside the proxy, and each refusal scans the whole map under the write lock

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` · Once the map is full, a new client behind the proxy completes the read side, but every reply goes straight to the header address. Its handshake never finishes, and writes for every existing connection slow down.

When `remember` cannot store an entry, it returns quietly. Its caller has already decided to report the datagram from the client address:

```go
	if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL {
		for k, peer := range c.peers { // ← full scan on every unknown key while full, holding c.mu
			if now.Sub(peer.lastSeen) > proxiedPeerTTL {
				delete(c.peers, k)
			}
		}
		c.lastPrune = now
	}
	if !known && len(c.peers) >= maxProxiedPeers {
		return // ← nothing stored; process() still returns ok=true with the client address
	}
	c.peers[key] = proxiedPeer{proxy: proxy, lastSeen: now}
```

Filling the map needs no spoofing. Any client behind the real proxy that sends from about 65,536 distinct source address/port pairs fills it, which is trivial from an IPv6 /64. Re-sending within 5 minutes keeps the entries alive. After that, a probe showed `full map: reported src 203.0.113.7:4433 reply sent to 203.0.113.7:4433`. That means Caddy sends handshake packets to an address taken from a header, not to the proxy the client actually used.

A benchmark measured the scan at 456,695 ns per refused new key, compared with 47.9 ns for a known key. That scan runs under the mutex every `WriteTo` takes, so about 2,200 new keys per second keeps the lock held continuously.

The new test pins the fail-open behavior as intended at `packetconnwrapper_test.go:197`:

```go
	conn.remember(testClient, testProxy)
	if len(conn.peers) != maxProxiedPeers {
		t.Fatalf("remembered %d clients, want at most %d", len(conn.peers), maxProxiedPeers)
	}
	if _, err := pc.WriteTo([]byte("reply"), testClient); err != nil {
		t.Fatal(err)
	}
	if fake.out[0].addr.String() != testClient.String() {
		t.Fatalf("reply to an unremembered client went to %v", fake.out[0].addr)
	}
```

> 🔧 **Fix:** a datagram whose client cannot be recorded for reply routing is not reported as coming from that client, and refusing a key at capacity costs constant time and does not hold the lock that writes need. The cap keeps holding, and known clients keep routing through their proxy. The test must assert the new behavior through `ReadFrom` and `WriteTo`, not by calling `remember` directly.

---

### 🟡 3 · The allow/deny/fallback configuration now lives in two modules

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:78` · The next change to how `proxy_protocol` reads its trust list, such as accepting a bare IP as a /32 (a probe showed that `allow 10.0.0.1` fails Provision even though the Caddyfile docs say `<IPs...>`), will reach one of the two wrappers and not the other.

`upstreamPolicy` was extracted so both wrappers share it, but the parsing that feeds it was copied. The new module's Provision at `packetconnwrapper.go:78`:

```go
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)
		if err != nil {
			return err
		}
		pp.allow = append(pp.allow, ipnet)
	}
```

The existing ListenerWrapper's Provision at `listenerwrapper.go:90`:

```go
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)
		if err != nil {
			return err
		}
		pp.allow = append(pp.allow, ipnet)
	}
```

The same copying applies to the `Allow`/`Deny`/`FallbackPolicy` fields and their docs, and to the `allow`/`deny`/`fallback_policy` arms of the two `UnmarshalCaddyfile` switches (`module.go:62` and `module.go:99`). The two policy docs already describe the same policies differently.

> 🔧 **Fix:** the trust configuration (fields, CIDR parsing, Caddyfile options) is defined once and shared by both wrappers. The TCP wrapper's JSON and Caddyfile behavior must not change.

---

### 🟡 4 · Provision, buffer passthrough, pruning and the unix trust path have no test

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go` and the refactored `upstreamPolicy` in `listenerwrapper.go` change, and no test reaches these cases. The coverage run showed Provision, SetReadBuffer, SetWriteBuffer and `underlying` at 0%, because `wrapForTest` parses the CIDRs itself.

| Case | Input | Expected |
|---|---|---|
| Provision parses and rejects CIDRs | `Allow: ["10.0.0.0/8"]`, then `Allow: ["not-a-cidr"]` | the first wrapper routes as in the policy tests; the second returns an error |
| buffer sizing reaches the socket | wrap a `fakeClosePacketConn` over a real `*net.UDPConn`, call `SetReadBuffer` and `SetWriteBuffer` | both return nil; an opaque conn returns `errors.ErrUnsupported` |
| idle entries are pruned and clients re-admitted | an entry with `lastSeen` older than 5 minutes, then a new client after `lastPrune` + TTL | the expired entry is gone, and replies to it go out unchanged |
| unix upstream is trusted for datagrams | a `unixgram` upstream with a header and `fallback_policy REJECT` | the header's client address is used |
| explicit `fallback_policy REJECT` and `USE` | a header datagram from an unlisted upstream | REJECT drops it; USE reports the header's client |
| IPv4-mapped reply key | read a header with a 4-byte client, then `WriteTo` the 16-byte form of the same address | the reply goes to the proxy |
| a TCP-transport or v1 header inside a datagram | a `TCPv4` v2 header, and a `PROXY TCP4 …` v1 header | a decided, asserted outcome (accepted with the client address, or dropped) |

> 🔧 **Fix:** each row has a test that goes red with the corresponding code reverted, and the existing policy tests keep passing.

---

Out of scope, but worth a look:
- Pass 2 confirmed by experiment the reload behavior the description flags as untested. A pooled QUIC listener keeps the first config's wrappers (`old wrapper calls 1 new wrapper calls 0 same shared: true`), so removing a proxy CIDR keeps it trusted on HTTP/3 while TCP drops it. The `ListenQUIC` doc doesn't list packet-conn wrappers among its "first creator wins" settings.
- Any packet-conn wrapper hides `SyscallConn` and the OOB methods from quic-go, so DF/PMTU discovery, GSO, ECN and source-address pinning are off. On top of that, quic-go's 1452-byte read buffer truncates datagrams that carry a PROXY header and a QUIC packet over about 1424 bytes.
