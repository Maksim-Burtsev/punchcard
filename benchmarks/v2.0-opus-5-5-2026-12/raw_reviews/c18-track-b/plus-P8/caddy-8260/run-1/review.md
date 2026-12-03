## 🟠 Ship after #1.

Finding #1 must be fixed before merge, because a full reply table sends packets straight to whatever client address a header claims. #2 is a design problem in the same table and should ideally be fixed in this PR. #3 and #4 can follow later.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Once the client table is full, replies skip the proxy and go to the address the header claims | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` |
| 2 | 🟡 DESIGN | One table for the whole socket, keyed by the claimed address, lets any trusted sender reroute another client's replies | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:212` |
| 3 | 🟡 DESIGN | The allow/deny/fallback config is now parsed in two copies | `modules/caddyhttp/proxyprotocol/module.go:89` |
| 4 | 🟡 DESIGN | The table's expiry, the CIDR parsing and the buffer pass-through have no test | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go` |

---

### 🔴 1 · Once the client table is full, replies skip the proxy and go to the address the header claims

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` · After 65,536 fresh entries, Caddy sends a new proxied client's QUIC replies straight to the IP:port in its header. Real clients behind the proxy then break, and anyone allowed to send headers can aim Caddy's packets at any address.

`process` reports the header's address to quic-go even when `remember` refuses to store it, at `packetconnwrapper.go:182`:

```go
	c.remember(client, upstream)
	return n, client, true // ← returned even when remember stored nothing
```

The refusal happens silently in `remember`, at `packetconnwrapper.go:197`. Whenever the map is full, every datagram from an unknown client also triggers a full prune scan under the lock:

```go
	if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL {
		for k, peer := range c.peers { // ← 65,536 iterations per new client while full
			if now.Sub(peer.lastSeen) > proxiedPeerTTL {
				delete(c.peers, k)
			}
		}
		c.lastPrune = now
	}
	if !known && len(c.peers) >= maxProxiedPeers {
		return // ← nothing records that this client's replies need the proxy
	}
```

`WriteTo` finds no entry, so the reply goes out to the claimed address. The PR's own test asserts exactly that, at `packetconnwrapper_test.go:204`:

```go
	if fake.out[0].addr.String() != testClient.String() {
```

Two finders reproduced this with the PR's fake conn: a full map followed by one new header led to `reply sent to 192.0.2.77:53`. One of them timed the scan at about 442 µs for each datagram from a new client. A busy site behind one proxy reaches the cap with legitimate traffic: more than 65,536 client addresses within 5 minutes. From then on, every new client's handshake replies go to an address the client is not listening on, and nothing is logged.

> 🔧 **Fix:** A reply for an address taken from a header must never go straight to that address. When no route can be recorded, the datagram is dropped, or room is made at bounded cost. Clients the table already knows keep routing through their proxy.

---

### 🟡 2 · One table for the whole socket, keyed by the claimed address, lets any trusted sender reroute another client's replies

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:212` · Any sender whose headers are trusted can redirect every reply for an existing client to itself with one datagram that names that client's IP:port. Under `allow`, that means any allowed host or anyone spoofing one; under `fallback_policy USE`, any host at all. This includes clients that connect directly without a proxy.

`remember` overwrites the route on every header and never checks it against the client's real traffic. `WriteTo` applies the lookup to every `*net.UDPAddr`, at `packetconnwrapper.go:212`:

```go
func (c *packetConn) WriteTo(p []byte, addr net.Addr) (int, error) {
	if udpAddr, ok := addr.(*net.UDPAddr); ok {
		c.mu.Lock()
		peer, ok := c.peers[peerKey(udpAddr)] // ← keyed by client address only, last writer wins
		c.mu.Unlock()
		if ok {
			addr = peer.proxy
		}
	}
	return c.PacketConn.WriteTo(p, addr)
}
```

A finder ran this with the PR's fake conn. A client was reading directly from `198.51.100.9:5555`. After one header naming that address arrived from another sender, the client's reply went to `192.0.2.66:1`. In a second run, two proxies relayed clients with the same address, and replies for the first proxy's client went to `10.0.0.2:40000`, the second proxy. Over TCP a PROXY header only relabels its own connection. Over UDP, as built here, it also decides where other connections' packets go. The PR description warns about spoofed proxy addresses, but not about this cross-client effect. A route kept per connection, or carried inside the address value quic-go passes back to `WriteTo`, would avoid the shared table. I have not checked that option against quic-go.

> 🔧 **Fix:** A datagram can only set the reply route for its own flow. Replies to clients that connected directly are never redirected. Replies for a proxied client keep going to the proxy it came through.

---

### 🟡 3 · The allow/deny/fallback config is now parsed in two copies

`modules/caddyhttp/proxyprotocol/module.go:89` · The policy decision was moved into a shared function, but the config that feeds it was copied. Any change to these options now has to be made twice, and the next proxy-protocol wrapper would make a third copy.

The new `PacketConnWrapper.UnmarshalCaddyfile` at `module.go:89` repeats the `allow`, `deny` and `fallback_policy` cases of `ListenerWrapper.UnmarshalCaddyfile` at `module.go:42`. Only `timeout` is missing:

```go
		case "allow":
			w.Allow = append(w.Allow, d.RemainingArgs()...)
		case "deny":
			w.Deny = append(w.Deny, d.RemainingArgs()...)
		case "fallback_policy":
```

`PacketConnWrapper.Provision` at `packetconnwrapper.go:77` repeats the CIDR loops of `ListenerWrapper.Provision` at `listenerwrapper.go:89`:

```go
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)
		if err != nil {
			return err
		}
		pp.allow = append(pp.allow, ipnet)
	}
```

The `Allow`, `Deny` and `FallbackPolicy` fields and their docs are also declared twice (`listenerwrapper.go:45`, `packetconnwrapper.go:41`).

> 🔧 **Fix:** The trust configuration (fields, parsing and Caddyfile handling) has one definition that both wrappers use. The JSON and Caddyfile syntax of both wrappers stay unchanged.

---

### 🟡 4 · The table's expiry, the CIDR parsing and the buffer pass-through have no test

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go` and `module.go` are changed, and no test covers these cases. One finder applied all of the listed changes together, and the package's tests still passed under `-race`.

| Case | Input | Expected |
|---|---|---|
| an idle entry expires | a client remembered, then the clock moved past `proxiedPeerTTL` | the entry is pruned and a new client can take its place (the current test calls `remember` within one instant, so nothing is ever older than the TTL) |
| a bad CIDR in `allow` or `deny` | `Provision` with `Allow: ["10.0.0.0/33"]` | an error is returned (`wrapForTest` parses the CIDRs itself and never calls `Provision`) |
| `REJECT` as the fallback policy | an upstream on no list, with and without a header | the headered datagram is dropped and the plain one is passed through |
| an upstream on both lists | `allow 10.0.0.0/8`, `deny 10.0.0.1/32`, a header from 10.0.0.1 | the datagram is dropped, because deny wins |
| buffer sizing reaches the socket | `SetReadBuffer` and `SetWriteBuffer` on a wrapped `*net.UDPConn` that sits behind an `Unwrap` chain | the call reaches the UDP socket instead of returning `ErrUnsupported` |
| reads and writes at the same time | `ReadFrom` and `WriteTo` on separate goroutines, with a fake conn that is safe for concurrent use | clean under `-race` (today's fake conn is single-goroutine, so removing the mutex goes unnoticed) |
| Caddyfile error branches | `proxy_protocol { alow 10.0.0.0/8 }`, `fallback_policy` with no argument | both fail to adapt |

> 🔧 **Fix:** Each row has a test that fails with the change reverted, and the existing policy and reply-routing tests keep passing.

Out of scope, but worth a look: since packet conn wrappers were added, any configured wrapper stops quic-go from seeing the `*net.UDPConn` underneath (`listeners.go:467`). That turns off path-MTU discovery, GSO and ECN for every HTTP/3 connection.
