## 🟠 Ship after #1, #2.

Fix #1 and #2 before merging: both come from how the 65536-client cap behaves once the table is full. #3–#6 can follow in this PR or a later one.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Once the table is full, replies to new clients skip the proxy and go to the address in the header | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:205` |
| 2 | 🔴 BLOCKER | A full table of fresh entries makes every new-client datagram scan all 65536 entries under the lock | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` |
| 3 | 🟡 DESIGN | One datagram with a header can take over where another client's replies go | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` |
| 4 | 🟡 DESIGN | Every dropped datagram and every client that doesn't fit in the table disappears without a trace | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:150` |
| 5 | 🟡 DESIGN | The allow/deny/fallback config and its parsing now exist twice | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` |
| 6 | 🟡 DESIGN | The new wrapper's branches and the refactored TCP policy have no tests | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go` |

---

### 🔴 1 · Once the table is full, replies to new clients skip the proxy and go to the address in the header

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:205` · When 65536 client addresses have been seen in the last five minutes, every new client behind the proxy fails its handshake. The server also starts sending handshake packets to whatever address a header names.

At the cap, `remember` returns without storing anything (`packetconnwrapper.go:205`):

```go
	if !known && len(c.peers) >= maxProxiedPeers {
		return                                  // ← nothing stored
	}
	c.peers[key] = proxiedPeer{proxy: proxy, lastSeen: now}
```

`process` still reports the header's address to quic-go as though it had been remembered (`packetconnwrapper.go:182`):

```go
	c.remember(client, upstream)
	return n, client, true                    // ← reported even when remember did nothing
```

`WriteTo` finds no entry, so the reply leaves Caddy's socket aimed straight at the claimed client (`packetconnwrapper.go:212`):

```go
func (c *packetConn) WriteTo(p []byte, addr net.Addr) (int, error) {
	if udpAddr, ok := addr.(*net.UDPAddr); ok {
		c.mu.Lock()
		peer, ok := c.peers[peerKey(udpAddr)]
		c.mu.Unlock()
		if ok {                               // ← false for every client past the cap
			addr = peer.proxy
		}
	}
	return c.PacketConn.WriteTo(p, addr)
```

A finder tested this with real sockets on 127.0.0.1, a full table, and a proxy relaying a client datagram. The reply reached the client directly (`client got direct: n=5`), and the proxy's read timed out (`proxy got: n=0 … i/o timeout`). For a large site, 65536 distinct client address:port pairs in five minutes is normal traffic, not an attack. An attacker who fills the table also turns the server into a reflector. QUIC's 3× anti-amplification limit only caps how much it sends to each address.

> 🔧 **Fix:** A datagram whose client cannot be remembered is never reported under the header's address. No reply ever goes to an address taken from a header except through the proxy that sent the header. Clients already in the table keep routing to their proxy.

---

### 🔴 2 · A full table of fresh entries makes every new-client datagram scan all 65536 entries under the lock

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` · While the table is full and every entry is under five minutes old, the whole HTTP/3 socket can read only about 2,200 datagrams per second. Established connections are affected too.

The prune condition in `remember` is true for every unknown client once the table is full, and `lastPrune` does not rate-limit that half of the condition (`packetconnwrapper.go:197`):

```go
	if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL {
		for k, peer := range c.peers {        // ← 65536 iterations, nothing expired, nothing freed
			if now.Sub(peer.lastSeen) > proxiedPeerTTL {
				delete(c.peers, k)
			}
		}
		c.lastPrune = now
	}
```

This runs inside `ReadFrom`, which quic-go calls from a single reading goroutine. `WriteTo` takes the same `c.mu` for every outgoing packet on every connection. Two finders measured it independently with a full, fresh table. One got `per unknown remember when full: 455.235µs (=> max 2197 datagrams/s)`. The other got `2000 new-client datagrams with full map took 902.710375ms (451.355µs/datagram)`. Anyone who can keep the table full can hold the listener at that rate: heavy legitimate traffic, an allowed proxy that forwards forged sources, or a sender under `fallback_policy use`.

> 🔧 **Fix:** Making room or turning a client away when the table is full costs a bounded amount of work per datagram, independent of the table size. Expired entries are still removed, and a known client is still refreshed.

---

### 🟡 3 · One datagram with a header can take over where another client's replies go

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` · Any datagram whose header names a victim's address:port redirects all of that victim's replies to the sender. quic-go has not decrypted or checked the payload at that point.

`process` calls `remember` on header parsing alone, before quic-go sees the payload (`packetconnwrapper.go:182`):

```go
	c.remember(client, upstream)
	return n, client, true
```

`remember` overwrites whatever proxy was stored for that key (`packetconnwrapper.go:208`):

```go
	c.peers[key] = proxiedPeer{proxy: proxy, lastSeen: now}   // ← last sender wins, no check
```

quic-go does not notice. The remote address it records for the connection has not changed, so it never starts path validation. A finder ran two probes:
- With `fallback_policy USE`, a sender claiming a direct client's address got that client's replies (`reply for direct client 192.0.2.50:7000 sent to 198.51.100.9:5555`). The client's own later datagrams without a header did not undo it.
- A datagram spoofed from the allowed proxy's IP on another source port moved a live client to that port (`reply for 203.0.113.7:4433 sent to 10.0.0.1:9999`).

The description already says forged sources can claim any client address. The new consequence is that they can also break other clients' connections. Over TCP, a header could only relabel the sender's own connection.

> 🔧 **Fix:** A datagram the transport has not authenticated cannot move an established client's reply route to another upstream, and a client's own direct traffic is never redirected through a mapping someone else created. A client that really does move between proxies still routes correctly.

---

### 🟡 4 · Every dropped datagram and every client that doesn't fit in the table disappears without a trace

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:150` · An operator whose proxy stops sending headers under `require`, or whose `allow` list is wrong, loses all HTTP/3 traffic with nothing in the logs. The same silence covers the full-table failure in #1.

Each drop branch in `process` returns `false`, and the error is discarded (`packetconnwrapper.go:150`):

```go
	policy, err := upstreamPolicy(upstream, c.wrapper.allow, c.wrapper.deny, c.wrapper.FallbackPolicy)
	if err != nil {
		return 0, nil, false                 // ← error discarded
	}
```

`ReadFrom` then loops to the next datagram without counting anything (`packetconnwrapper.go:131`):

```go
	for {
		n, addr, err := c.PacketConn.ReadFrom(p)
		if err != nil {
			return n, addr, err
		}
		n, src, ok := c.process(p[:n], addr)
		if ok {
			return n, src, nil
		}                                     // ← dropped: no log, no counter
	}
```

The module has no logger. `Provision` ignores `ctx`, even though the repo's `AGENTS.md` asks modules to keep `ctx.Logger()`. On TCP, the same misconfiguration still shows up as failed reads or handshakes.

> 🔧 **Fix:** An operator can tell from outside the process that datagrams are being dropped, and why: no header, malformed header, rejected upstream, or table full. The signal is rate-limited so an attacker cannot use it to flood the logs.

---

### 🟡 5 · The allow/deny/fallback config and its parsing now exist twice

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` · The next change to how proxies are trusted (accepting bare IPs, a new option, a new policy) has to be made twice, and the TCP and UDP wrappers can drift apart without anyone noticing.

The new `Provision` at `packetconnwrapper.go:77`:

```go
func (pp *PacketConnWrapper) Provision(ctx caddy.Context) error {
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)
```

The existing one at `listenerwrapper.go:89`:

```go
func (pp *ListenerWrapper) Provision(ctx caddy.Context) error {
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)
```

Two more parts are also copied:
- The `allow`/`deny`/`fallback_policy` Caddyfile branches at `module.go:62` and `module.go:99`.
- The `Allow`/`Deny`/`FallbackPolicy` fields and their docs. The two doc comments already describe `Allow` differently.

The diff moved the policy decision into the shared `upstreamPolicy` but left the config it reads in two copies. The test helper `wrapForTest` adds a third copy of the CIDR parsing (`packetconnwrapper_test.go:60`).

> 🔧 **Fix:** The trust configuration and its parsing live in one place that both wrappers use. The JSON and Caddyfile syntax of `caddy.listeners.proxy_protocol` stays the same.

---

### 🟡 6 · The new wrapper's branches and the refactored TCP policy have no tests

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go` and `listenerwrapper.go` change, and no test reaches these cases. A finder applied one mutant per branch, and only the REJECT drop made a test fail:

| Case | Input | Expected |
|---|---|---|
| `Provision` is used | `wrapForTest` replaced by a real `Provision` call with `Allow: ["10.0.0.0/8"]`, `Deny: ["10.0.0.66/32"]`; datagrams with a header from 10.0.0.1 and 10.0.0.66 | the first is reported as the header's client, the second is dropped |
| invalid CIDR | `Allow: ["10.0.0.1"]` | `Provision` returns an error |
| `fallback_policy reject` with no allow/deny | `[withHeader, plain]` from 10.0.0.1 | only `plain` comes through |
| SKIP with a header | `FallbackPolicy: SKIP`, a datagram with a header | delivered byte-for-byte, header included |
| TCP source address in the header | v2 `TCPv4` header (or v1 `PROXY TCP4`) from an allowed proxy | reported as `*net.UDPAddr` 203.0.113.x, and `WriteTo` goes to the proxy |
| IPv4-mapped key | UDPv6 header with source `::ffff:203.0.113.7:4433`, then `WriteTo(203.0.113.7:4433)` | the reply goes to the proxy |
| TTL pruning | entries and `lastPrune` older than 5 minutes, then `remember(newClient)` | stale entries are removed, the new client is stored |
| unixgram upstream | `fallback_policy reject`, upstream `&net.UnixAddr{Net:"unixgram"}` with a name, datagram with a header | accepted with the header's address |
| `SetReadBuffer`/`SetWriteBuffer` | wrapper over a real `*net.UDPConn` behind an `Unwrap()` chain, and over the fake conn | `nil` on the real conn, `errors.ErrUnsupported` on the fake |
| concurrent read and write | parallel `ReadFrom` and `WriteTo` on one wrapper under `-race` | no race reported |
| Caddyfile errors | `proxy_protocol foo`, `fallback_policy` with no argument, `fallback_policy bogus`, an unknown subdirective | each returns an error |
| refactored TCP `upstreamPolicy` | denied IP, fallback values, an upstream that is not host:port | REJECT, the fallback policy, REJECT with an error |

> 🔧 **Fix:** Every row has a test that fails with its branch reverted, and the existing tests keep passing.

---

Out of scope, but worth knowing:
- Any packet conn wrapper hides the raw socket from quic-go: no DF bit (so no path-MTU discovery), no ECN, no GSO, and no packet info. The reply's source IP on a wildcard bind therefore comes from the routing table. That behaviour comes from `ListenQUIC` (#7180).
- The reload behaviour you flagged is real: the wrapper is applied only inside the pooled listener's constructor at `listeners.go:477`.
