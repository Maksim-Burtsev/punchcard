## 🟠 Ship after #1.

Finding #1 must be fixed before merge: once the reply-routing table fills up, every new HTTP/3 client behind the proxy has its handshake broken. #2–#5 are design debt and missing tests that can be closed in this PR or soon after.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | A full peer table sends new clients' replies around the proxy, breaking their handshakes | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:191` |
| 2 | 🟡 DESIGN | While the table is full, each datagram from an unknown client scans the whole map under the lock that every write takes | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` |
| 3 | 🟡 DESIGN | A reload never applies a changed `allow`/`deny`/`fallback_policy` to HTTP/3, while TCP does apply it | `listeners.go:455` |
| 4 | 🟡 DESIGN | CIDR provisioning and Caddyfile parsing are copied from the listener wrapper instead of shared | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` |
| 5 | 🟡 DESIGN | Several policy arms and helpers of the packet conn wrapper have no test | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go` |

---

### 🔴 1 · A full peer table sends new clients' replies around the proxy, breaking their handshakes

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:191` · Once 65,536 client addresses have been seen in the last 5 minutes, every new client behind the proxy gets its QUIC replies from Caddy's own IP instead of through the proxy, and its handshake fails.

When the table is full, `remember` returns without storing anything:

```go
func (c *packetConn) remember(client *net.UDPAddr, proxy net.Addr) {
	key := peerKey(client)
	now := time.Now()
	c.mu.Lock()
	defer c.mu.Unlock()
	_, known := c.peers[key]
	if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL {
		for k, peer := range c.peers {
			if now.Sub(peer.lastSeen) > proxiedPeerTTL {
				delete(c.peers, k)
			}
		}
		c.lastPrune = now
	}
	if !known && len(c.peers) >= maxProxiedPeers {
		return // ← nothing stored, but the caller still reports the client address
	}
	c.peers[key] = proxiedPeer{proxy: proxy, lastSeen: now}
}
```

`process` still hands quic-go the header's client address (`packetconnwrapper.go:182`). `WriteTo` then finds no entry and writes straight to the client's real address:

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
	return c.PacketConn.WriteTo(p, addr) // ← unremembered client: sent directly, bypassing the proxy
}
```

The client is talking to the proxy's address, so packets arriving from the backend's IP are dropped by its NAT or connected socket. One finder's probe filled the table and printed `client accepted ok=true src=203.0.113.7:4433` followed by `reply sent to 203.0.113.7:4433 (proxy is 10.0.0.1:40000)`.

No forged packets are needed to fill the table:
- An entry lives 5 minutes after its last datagram, while caddy's QUIC connections die after quic-go's 30s idle default. A proxy that relays about 218 new client address/port pairs per second fills the table with normal traffic.
- Any internet host sending through a legitimate caddy-l4 relay can fill it by sending from about 65k source ports. The payload need not be valid QUIC, because `remember` runs before quic-go sees the datagram.

Because the table is keyed only by the client address, any upstream that resolves to USE can also redirect an existing client's replies with one datagram. The same probe printed `after one garbage datagram from 192.0.2.66:9999, reply for 203.0.113.7:4433 goes to 192.0.2.66:9999`.

`TestPacketConnWrapperBoundsRememberedClients` (`packetconnwrapper_test.go:204`) asserts the direct-to-client reply as the intended behavior.

> 🔧 **Fix:** a datagram reported to quic-go under a client address must always have a reply route back through the proxy it came from, and that route must belong to the connection that created it, not to whichever upstream named the address last. When the route cannot be recorded, the datagram is not reported under the client address. Memory stays bounded, and replies for proxied clients keep going to their proxy.

---

### 🟡 2 · While the table is full, each datagram from an unknown client scans the whole map under the lock that every write takes

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` · While the table is full, every datagram from an unknown client walks all 65,536 entries while holding `c.mu`. `WriteTo` takes that same mutex for every outgoing packet on every connection.

This is the condition in `remember` that triggers the scan:

```go
	if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL { // ← true on every unknown-client datagram while full
		for k, peer := range c.peers {
```

One finder measured 455µs per datagram in this state. All of it happens on quic-go's single read loop, and outgoing writes for all connections wait on the same lock. The cap was meant to stop table growth, but whoever fills it (see #1) also slows the listener for clients that are already connected.

> 🔧 **Fix:** when the table is full, handling a datagram from an unknown client costs about the same as from a known one; expired entries are still removed within a bounded time.

---

### 🟡 3 · A reload never applies a changed `allow`/`deny`/`fallback_policy` to HTTP/3, while TCP does apply it

`listeners.go:455` · An operator who removes a proxy from `allow` or adds a `deny` and reloads still has HTTP/3 trusting the old proxy, with no error. The TCP `proxy_protocol` wrapper picks up the same change.

In `ListenQUIC`, packet conn wrappers are applied only inside the constructor of the pooled listener:

```go
	sharedEarlyListener, _, err := listenerPool.LoadOrNew(lnKey, func() (Destructor, error) {
		lnAny, err := na.Listen(ctx, portOffset, config)
		...
			// wrap packet conn before QUIC
			for _, pcWrapper := range opts.PacketConnWrappers {
				h3ln = pcWrapper.WrapPacketConn(h3ln) // ← runs only the first time this address is listened on
			}
```

A reload starts the new config before stopping the old one, so `LoadOrNew` returns the existing listener. One finder's experiment printed `old wrapper applied 1 times, new wrapper applied 0 times`.

Adding `proxy_protocol` to a running server has the same problem: headers are never stripped, so every proxied HTTP/3 packet fails decryption until a restart. The description says this should happen. The pooling came from #7180, but this change is the first to place trust settings behind it.

> 🔧 **Fix:** after a reload that changes this wrapper's trust settings, either the new settings are in force for HTTP/3 or the reload fails with an error; a reload with no change keeps the shared listener running.

---

### 🟡 4 · CIDR provisioning and Caddyfile parsing are copied from the listener wrapper instead of shared

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` · The policy decision is shared through `upstreamPolicy`, but the allow/deny parsing it depends on is now in two places. Any later fix to CIDR handling, such as accepting bare IPs, has to be made twice or the two wrappers will disagree.

The new `Provision` at `packetconnwrapper.go:77`:

```go
func (pp *PacketConnWrapper) Provision(ctx caddy.Context) error {
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)
		if err != nil {
			return err
		}
		pp.allow = append(pp.allow, ipnet)
	}
```

The existing `Provision` at `listenerwrapper.go:89`:

```go
func (pp *ListenerWrapper) Provision(ctx caddy.Context) error {
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)
		if err != nil {
			return err
		}
		pp.allow = append(pp.allow, ipnet)
	}
```

The `allow`/`deny`/`fallback_policy` cases in `module.go` are also copied line for line from the listener wrapper's `UnmarshalCaddyfile`, without `timeout`.

> 🔧 **Fix:** the allow/deny/fallback settings are parsed and provisioned in one place shared by both wrappers; the TCP wrapper's Caddyfile syntax and JSON stay unchanged.

---

### 🟡 5 · Several policy arms and helpers of the packet conn wrapper have no test

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go` and `module.go` change, and no test reaches the cases below. One finder applied the mutations behind these rows (and two more) together, and the package's tests all stayed green.

| Case | Input | Expected |
|---|---|---|
| SKIP with a header present | `FallbackPolicy: PolicySKIP`, a datagram carrying a v2 header from `10.0.0.1:40000` | the raw header and payload are returned unchanged, from the proxy address |
| TCP-family or v1 header over UDP | allow `10.0.0.0/8`, `PROXY TCP4 203.0.113.7 10.0.0.2 4433 443\r\n` + payload | payload from `203.0.113.7:4433`, and a reply to that address goes to the proxy |
| UNSPEC or unix source in the header | allow `10.0.0.0/8`, a v2 header with `TransportProtocol: UNSPEC` | payload from the proxy address, nothing remembered |
| IPv4-mapped key normalization | read a UDPv4 header (4-byte IP), then `WriteTo` the same client given as a 16-byte `net.ParseIP` address | the reply goes to the proxy |
| client moves to another proxy | client C via proxy P1, then C via proxy P2 (both allowed) | `WriteTo(C)` goes to P2 |
| TTL pruning | entries with `lastSeen` 6 minutes ago, then a new client | stale entries are removed and the new client is stored |
| buffer passthrough through `Unwrap` | wrapped conn → `Unwrap()` → conn that records `SetReadBuffer(n)` | the inner conn receives `n`; with no setter anywhere, `errors.ErrUnsupported` is returned |
| bad CIDR at provision | `Allow: ["10.0.0.0/33"]` passed to `Provision` | an error is returned |
| Caddyfile errors | `proxy_protocol foo`, `fallback_policy` with no argument, an unknown subdirective | `UnmarshalCaddyfile` returns an error |
| unix upstream trust in the shared `upstreamPolicy` | `&net.UnixAddr{Net: "unixgram"}` with a header | USE: client address from the header, reply routed to the unix address |

> 🔧 **Fix:** each row has a test that goes red when the behavior it names is removed, and the existing policy table keeps passing.

---

Out of scope, but worth a look: any packet conn wrapper hides the real `*net.UDPConn` from quic-go. Under this wrapper that silently turns off path-MTU discovery, GSO, ECN and packet-info (which picks the reply's source IP on wildcard binds). The `SetReadBuffer` passthrough also skips quic-go's `RCVBUFFORCE` fallback and its warning.
