## 🟠 Ship after #1, #2.

Findings #1 and #2 must be fixed before merge: in both, a header in a datagram decides where Caddy sends replies for traffic that header doesn't own. #3–#6 can follow.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | One forged header redirects every reply for that client address, including clients that connect directly | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` |
| 2 | 🔴 BLOCKER | A full client table fails open: replies skip the proxy, and every new client triggers a scan of the whole table | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` |
| 3 | 🟡 DESIGN | The PROXY header shares quic-go's fixed 1452-byte read buffer, so large client packets are truncated and dropped | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:130` |
| 4 | 🟡 DESIGN | Every rejected datagram is dropped without a trace | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:165` |
| 5 | 🟡 DESIGN | The allow/deny/fallback config is copied rather than shared, and the test helper is a third copy | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` |
| 6 | 🟡 DESIGN | The policy, routing and parsing branches have no test that goes red | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go` |

---

### 🔴 1 · One forged header redirects every reply for that client address, including clients that connect directly

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` · Any sender the policy treats as USE can take over the reply path of another client's live connection with one datagram. The datagram's payload is never checked.

`process` records the route as soon as a header parses, before quic-go has looked at the payload:

```go
	c.remember(client, upstream)   // ← keyed by the header's client address only; last writer wins
	return n, client, true
```

`WriteTo` then sends every reply for that address to whoever wrote the entry last:

```go
func (c *packetConn) WriteTo(p []byte, addr net.Addr) (int, error) {
	if udpAddr, ok := addr.(*net.UDPAddr); ok {
		c.mu.Lock()
		peer, ok := c.peers[peerKey(udpAddr)]   // ← no tie to the connection or to the proxy that first used this address
```

I ran a probe with `allow 10.0.0.0/8`. The real proxy 10.0.0.1 sends a valid datagram for 203.0.113.7:4433. A second sender, 10.9.9.9, sends a datagram with the same header and a garbage payload. Output:

```
reply for 203.0.113.7:4433 sent to 10.9.9.9:999 (real proxy 10.0.0.1:40000)
```

quic-go still routes the client's incoming packets by connection ID, so the connection stays alive but its replies go to the wrong host until it hits the idle timeout. A client that connects directly with no header is redirected the same way once a forged header names its ip:port.

The description says a forged sender can claim any client address. It does not say that the forger can also take over the replies of another client that is already connected. With `fallback_policy use` and no allow list, any host on the internet can do this.

> 🔧 **Fix:** a datagram must not be able to change the reply route of a client address that another upstream (or a direct sender) is already using; a single proxy's clients still get their replies through that proxy.

---

### 🔴 2 · A full client table fails open: replies skip the proxy, and every new client triggers a scan of the whole table

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` · After 65536 client addresses in 5 minutes (real or forged), new clients get their replies sent straight to the address in the header. Each new client also costs a full scan of the table while the lock is held.

The cap check in `remember`:

```go
	if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL {
		for k, peer := range c.peers {   // ← runs on every new-client datagram while the map is full
			if now.Sub(peer.lastSeen) > proxiedPeerTTL {
				delete(c.peers, k)
			}
		}
		c.lastPrune = now
	}
	if !known && len(c.peers) >= maxProxiedPeers {
		return   // ← entry dropped, but process() still reports the header's client address to quic-go
	}
```

`process` still returns the header's address, so `WriteTo` finds no entry and sends the reply to that address directly. I ran a probe that fills the map with 65536 entries and then sends one more proxied datagram. Output:

```
map full: read from 203.0.113.7:4433, reply sent to 203.0.113.7:4433 (proxy 10.0.0.1:40000)
```

For a real client behind the proxy, the connection fails. For a forged address, Caddy sends its handshake packets to a victim the attacker chose. Timing the same full map gave:

```
full table: 2000 new-client remembers took 919.972ms (459.986µs each)
known clients: 2000 remembers took 117.833µs (58ns each)
```

That scan runs on the single read loop and holds the mutex that every `WriteTo` also takes. A flood with rotating forged addresses therefore slows HTTP/3 down for every connection on the socket.

> 🔧 **Fix:** when the table can't take a new client, that datagram must be refused, never reported under an address whose replies would skip the proxy; the cost of handling a datagram at the cap must not grow with the table size; known clients keep being refreshed and routed.

---

### 🟡 3 · The PROXY header shares quic-go's fixed 1452-byte read buffer, so large client packets are truncated and dropped

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:130` · Client QUIC packets close to the maximum size arrive truncated behind the proxy and are silently dropped as undecryptable.

With any wrapper in place, quic-go uses its basic read path, which reads each datagram into a fixed buffer at `quic-go@v0.63.0/sys_conn.go:119`:

```go
	// The packet size should not exceed protocol.MaxPacketBufferSize bytes
	// If it does, we only read a truncated packet, which will then end up undecryptable
	buffer.Data = buffer.Data[:protocol.MaxPacketBufferSize]
```

That buffer now has to hold the PROXY v2 header too: 28 bytes for IPv4, 52 for IPv6, more with TLVs. Over a real socket, a datagram with an IPv6 header carrying a 1452-byte payload read back as `got n=1400`, with no error. `ParseUDPDatagram` accepted the shortened payload. Clients' path-MTU probes and any client that sends full-size packets lose those packets.

> 🔧 **Fix:** a proxied datagram whose payload fits quic-go's packet size reaches quic-go whole; anything that can't be read whole is dropped as an error, never passed on as a valid packet.

---

### 🟡 4 · Every rejected datagram is dropped without a trace

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:165` · An operator with a wrong `allow` list, a proxy sending v1 headers, or a malformed TLV sees only that HTTP/3 doesn't work.

Each refusal in `process` turns into `ok=false`, and `ReadFrom` loops to the next datagram:

```go
	if err != nil || policy == goproxy.REJECT {
		return 0, nil, false
	}
```

The same is true of the policy-error branch, the REQUIRE branch and the full-table branch in #2. On TCP, goproxy reports a policy error from `Accept`, so it shows up in Caddy's output. This module has no logger at all, so nothing outside the process records that datagrams are being dropped or why.

> 🔧 **Fix:** a dropped datagram leaves a rate-limited, structured record of why (policy, malformed header, table full) in the module's logger; accepted datagrams stay free of logging.

---

### 🟡 5 · The allow/deny/fallback config is copied rather than shared, and the test helper is a third copy

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` · Any future change to how proxies are matched (bare IPs, a new policy, trusted unix sockets) must be made in two production places, and the tests won't notice if one is missed.

The diff moved the policy decision into `upstreamPolicy`, but copied the config it depends on. The new `Provision` at `packetconnwrapper.go:77`:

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

The existing one at `listenerwrapper.go:88`:

```go
func (pp *ListenerWrapper) Provision(ctx caddy.Context) error {
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)
		if err != nil {
			return err
		}
```

The Caddyfile `allow`/`deny`/`fallback_policy` cases at `module.go:99` repeat `module.go:62` line for line, as do the struct fields. `wrapForTest` at `packetconnwrapper_test.go:60` parses the CIDRs a third time instead of calling `Provision`. As a result, making `Provision` skip a bad CIDR left all four new tests green.

> 🔧 **Fix:** the proxy-trust config (fields, parsing, Caddyfile tokens) lives in one place that both wrappers use, and the tests set up the wrapper through `Provision`; the JSON and Caddyfile shapes of both modules stay as they are.

---

### 🟡 6 · The policy, routing and parsing branches have no test that goes red

`packetconnwrapper.go`, `listenerwrapper.go` and `module.go` change, and no test reaches these cases. Ten of these mutations were applied together and all four new tests stayed green, including under `-race`.

| Case | Input | Expected |
|---|---|---|
| bad CIDR | `allow 10.0.0.0/33` through `Provision` | provisioning fails |
| deny beats allow | upstream 10.0.0.66 with `allow 10.0.0.0/8`, `deny 10.0.0.66/32`, for both the UDP and TCP wrappers | header dropped (UDP) or REJECT (TCP), never USE |
| unix upstream trusted | upstream `*net.UnixAddr` with fallback IGNORE | header address used (USE) |
| IPv4-mapped key | header source `::ffff:203.0.113.7`, reply to the 4-byte form | reply goes to the proxy |
| v1 / TCP-transport header | `PROXY TCP4 203.0.113.9 … 1234 …` from an allowed proxy | reported as 203.0.113.9:1234, reply goes to the proxy |
| TTL pruning | entry last seen more than 5 minutes ago, then a new datagram | stale entry no longer routes |
| fallback REJECT / USE | `fallback_policy reject`, and `use` with no allow list | header datagram dropped; header address used |
| concurrent read/write | parallel `ReadFrom` and `WriteTo` under `-race` | no race reported |
| buffer sizing through Caddy's wrappers | `SetReadBuffer` on the wrapper over Caddy's `Unwrap()` chain | reaches the UDP socket, returns nil |
| Caddyfile errors | `proxy_protocol foo`, a bare `fallback_policy`, `fallback_policy bogus`, an unknown subdirective | adapt fails |

> 🔧 **Fix:** each row has a test that goes red with that branch reverted; the four existing tests keep passing.

---

Out of scope, but look at `listeners.go:467`: configuring any packet conn wrapper turns off quic-go's DF/path-MTU discovery, ECN, GSO and packet-info. The new `SetReadBuffer` comment's claim that buffer sizing works "as it does when no wrapper is configured" doesn't hold either, because the raw socket's force-and-verify path is skipped.
