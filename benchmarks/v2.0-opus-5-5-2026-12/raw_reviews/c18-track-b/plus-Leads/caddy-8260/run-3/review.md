## 🟠 Ship after #1.

Fix #1 before merge: once the client table is full, the HTTP/3 read path slows sharply and replies skip the proxy. #2 and #3 can be fixed in this PR or filed, and the missing tests (#4) should come with the fix for #1.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | A full client table stalls the read loop and sends new clients' replies around the proxy | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` |
| 2 | 🟡 DESIGN | Every dropped datagram vanishes without a trace | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:150` |
| 3 | 🟡 DESIGN | The allow/deny/fallback config is copied, not shared | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` |
| 4 | 🟡 DESIGN | Several new branches have no test that goes red | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go` |

---

### 🔴 1 · A full client table stalls the read loop and sends new clients' replies around the proxy

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` · Anyone on the internet can relay through the legitimate proxy from about 65,536 source ports, then send one datagram per port every few minutes. That fills the table. From then on, every HTTP/3 connection on that listener slows down, and new clients' replies go to the wrong place.

The cap in `remember` at `packetconnwrapper.go:197` triggers a full scan of the map, with the lock held, for every datagram from an unknown client once the map is full. It is not limited by `lastPrune`.

```go
	if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL {   // ← at the cap, true for every new client
		for k, peer := range c.peers {   // ← 65,536 iterations under c.mu
			if now.Sub(peer.lastSeen) > proxiedPeerTTL {
				delete(c.peers, k)
			}
		}
		c.lastPrune = now
	}
	if !known && len(c.peers) >= maxProxiedPeers {
		return   // ← client not stored, but process() still reports it as the source
	}
```

A probe test on the head commit (it runs `process()` against a full, fresh table) printed `per-datagram process() with full fresh map: 457.919µs`. quic-go reads the socket from a single goroutine. At that cost the loop handles about 2,000 such datagrams a second. Every outgoing packet also waits, because it takes the same lock in `WriteTo` at `packetconnwrapper.go:212`.

```go
func (c *packetConn) WriteTo(p []byte, addr net.Addr) (int, error) {
	if udpAddr, ok := addr.(*net.UDPAddr); ok {
		c.mu.Lock()   // ← blocks behind the scan
		peer, ok := c.peers[peerKey(udpAddr)]
		c.mu.Unlock()
		if ok {
			addr = peer.proxy
		}
	}
	return c.PacketConn.WriteTo(p, addr)   // ← client not stored: sent straight to the address in the header
}
```

A client that was not stored still gets a connection: quic-go accepts it and answers. The answers go straight to the client, which only talks to the proxy, so the handshake never finishes. The same probe printed `reply to new client went to: 203.0.113.99:5555 (proxy is 10.0.0.1:40000)`. `TestPacketConnWrapperBoundsRememberedClients` asserts this direct reply on purpose. The PR description gives the cap as protection against forged addresses, but it does not mention either of these effects.

> 🔧 **Fix:** At the cap, the cost per datagram stays independent of the table size, and a proxied client's packets never go anywhere except through a proxy (a client that can't be stored is refused or dropped, never answered directly). Clients already in the table keep routing through their proxy.

---

### 🟡 2 · Every dropped datagram vanishes without a trace

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:150` · An operator gets no signal when a policy or parse failure drops traffic. Examples: an `allow` range that misses the proxy's real address under `REQUIRE`, or a proxy that sends v1 or malformed headers. Clients simply time out on HTTP/3.

The drop branches in `process` at `packetconnwrapper.go:150` return `ok=false`, and `ReadFrom` loops to the next datagram. The error from `upstreamPolicy` is thrown away, and so is the parse error.

```go
	policy, err := upstreamPolicy(upstream, c.wrapper.allow, c.wrapper.deny, c.wrapper.FallbackPolicy)
	if err != nil {
		return 0, nil, false   // ← error discarded
	}
	if policy == goproxy.SKIP {
		return len(p), upstream, true
	}

	header, payload, err := goproxy.ParseUDPDatagram(p)
	if errors.Is(err, goproxy.ErrNoProxyProtocol) {
		if policy == goproxy.REQUIRE {
			return 0, nil, false   // ← silent
		}
		return len(p), upstream, true
	}
	if err != nil || policy == goproxy.REJECT {
		return 0, nil, false   // ← malformed and rejected look the same, and neither is recorded
	}
```

The wrapper has no logger, and nothing counts drops. Dropping a bad datagram is the right policy for UDP. What is missing is any record, outside the process, that the drop happened and why.

> 🔧 **Fix:** Each drop reason (policy error, header required but missing, header rejected, malformed header) leaves a signal an operator can see, rate-limited so a flood cannot become a logging DoS. Dropping the datagram stays the behaviour.

---

### 🟡 3 · The allow/deny/fallback config is copied, not shared

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` · The PR shares only the decision function. The fields, CIDR parsing and Caddyfile grammar now exist twice, so any future change to accepted inputs (such as bare IPs) has to be made in both wrappers or they drift.

The new `PacketConnWrapper.Provision` at `packetconnwrapper.go:77`:

```go
func (pp *PacketConnWrapper) Provision(ctx caddy.Context) error {
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)
		if err != nil {
			return err
		}
		pp.allow = append(pp.allow, ipnet)
	}
	for _, cidr := range pp.Deny {
		ipnet, err := netip.ParsePrefix(cidr)
		if err != nil {
			return err
		}
		pp.deny = append(pp.deny, ipnet)
	}
	return nil
}
```

The existing `ListenerWrapper.Provision` at `listenerwrapper.go:89`:

```go
func (pp *ListenerWrapper) Provision(ctx caddy.Context) error {
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)
		if err != nil {
			return err
		}
		pp.allow = append(pp.allow, ipnet)
	}
	for _, cidr := range pp.Deny {
		ipnet, err := netip.ParsePrefix(cidr)
		if err != nil {
			return err
		}
		pp.deny = append(pp.deny, ipnet)
	}
```

The same is true of `PacketConnWrapper.UnmarshalCaddyfile` at `module.go:89`: it is the listener's parser minus `timeout`. The test helper `wrapForTest` is a third copy of the CIDR parsing (see #4). The copies have already started to drift: the two wrappers' docs now describe `IGNORE` differently ("address from PROXY header" vs "keep the proxy's address").

> 🔧 **Fix:** The allow/deny/fallback fields, their parsing and their Caddyfile grammar live in one place that both wrappers use. The TCP wrapper's JSON and Caddyfile syntax keep working unchanged.

---

### 🟡 4 · Several new branches have no test that goes red

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go` and `module.go` change, and no test reaches the cases below. I broke each branch on purpose in a throwaway copy of the code (missing Provision, no `Unmap`, no prune loop, buffer setters always failing, no `TCPAddr` case), and the package's tests passed for all of them. Only the LOCAL branch and the cap were caught.

| Case | Input | Expected |
|---|---|---|
| `Provision` parses `allow`/`deny` (`wrapForTest` skips it and parses the CIDRs itself) | `Allow: ["10.0.0.0/33"]`; and `Allow: ["10.0.0.0/8"]` provisioned, then a header datagram from `10.0.0.1` | an error; then the client address from the header |
| IPv4-mapped client key | UDPv6 header with source `::ffff:1.2.3.4:5`, then `WriteTo` to `1.2.3.4:5` | the reply goes to the proxy |
| Entries older than the TTL are pruned | table holding entries with `lastSeen` more than 5 minutes ago, then a new client | the old entries are gone and the new client routes through the proxy |
| `*net.TCPAddr` header source | header with a TCP-family source | delivered as a `*net.UDPAddr` client; replies go to the proxy |
| `SetReadBuffer`/`SetWriteBuffer` through `Unwrap` | wrapped conn whose inner conn has the setter, reached via `Unwrap()`; and one with neither | the inner setter is called; `errors.ErrUnsupported` |
| Caddyfile errors | `proxy_protocol foo`, `timeout 5s` in the block, `fallback_policy` with no value, `fallback_policy bogus` | each one returns an error |
| `FallbackPolicy: REJECT` / `USE` with no allow list | `{withHeader, plain}` | REJECT keeps only `plain`; USE gives the client address, then the proxy address |

> 🔧 **Fix:** Each row has a test that fails when its branch is reverted, and the existing policy and reply tests keep passing.

---

Out of scope, but worth knowing:
- Any packet conn wrapper turns off quic-go's PMTUD, ECN, GSO and batched reads. `ListenQUIC` unwraps to the raw socket only when no wrapper is configured, so this predates this PR.
- Changed wrapper config does not take effect on reload. The PR description already flags this.
