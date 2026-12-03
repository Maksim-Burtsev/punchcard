## 🟠 Ship after #1.

Fix #1 before merging, because the wrapper silently drops full-size QUIC packets that Caddy tells clients it accepts. #2–#5 are design debt that can follow, ideally in this PR. #6 lists the tests that are missing.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | The PROXY header eats into quic-go's fixed 1452-byte read buffer, so full-size packets arrive truncated and are dropped | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:130` |
| 2 | 🟡 DESIGN | Any datagram with a header, before QUIC checks it, decides where a client's replies go | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` |
| 3 | 🟡 DESIGN | When the client table is full, replies skip the proxy and every new client triggers a full-table scan under the lock | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` |
| 4 | 🟡 DESIGN | Dropped datagrams leave no trace, so a wrong allow list or a bad proxy shows up only as HTTP/3 going dead | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:150` |
| 5 | 🟡 DESIGN | The allow/deny/fallback config now exists in two copies, while only the policy decision was shared | `modules/caddyhttp/proxyprotocol/module.go:89` |
| 6 | 🟡 DESIGN | Pruning, Provision, the shared policy and the edge branches have no test | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go` |

---

### 🔴 1 · The PROXY header eats into quic-go's fixed 1452-byte read buffer, so full-size packets arrive truncated and are dropped

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:130` · Clients sending QUIC packets near the size Caddy advertises lose them silently once a proxy is in front.

The wrapper reads the whole datagram, header included, into whatever buffer the caller passes, then strips the header:

```go
func (c *packetConn) ReadFrom(p []byte) (int, net.Addr, error) {
	for {
		n, addr, err := c.PacketConn.ReadFrom(p) // ← p is the caller's 1452-byte buffer; header + payload must fit
```

The wrapper hides the `*net.UDPConn`, so quic-go uses `basicConn`, which always passes a buffer of `MaxPacketBufferSize` (1452). The code is at `quic-go@v0.63.0/sys_conn.go:117`:

```go
func (c *basicConn) ReadPacket() (receivedPacket, error) {
	buffer := getPacketBuffer()
	// The packet size should not exceed protocol.MaxPacketBufferSize bytes
	// If it does, we only read a truncated packet, which will then end up undecryptable
	buffer.Data = buffer.Data[:protocol.MaxPacketBufferSize]
```

The server also advertises that same 1452 to clients as `MaxUDPPayloadSize` (`connection.go:336`). A v2 header adds 28 bytes for IPv4 and 52 for IPv6, plus any TLVs. So any QUIC packet larger than 1424 bytes (IPv4) still parses as a valid header, but the payload left after stripping it is truncated and fails decryption. Two finders checked this on a real loopback socket:
- A 1452-byte payload plus header came out of `ReadFrom` as `n=1424` with `err=<nil>`.
- A 1440-byte payload came out as `n=1424`.

The effects:
- Path-MTU probes through the proxy are lost.
- Coalesced packets lose their tail.
- A client whose first Initial is above about 1424 bytes cannot complete the handshake.

> 🔧 **Fix:** a datagram of up to 1452 bytes of QUIC payload plus the largest header the proxy may send reaches quic-go intact, and datagrams without a header keep the current read path.

---

### 🟡 2 · Any datagram with a header, before QUIC checks it, decides where a client's replies go

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` · One spoofed datagram can send a live connection's replies to the wrong proxy and stall it.

`process` records the client→proxy route for every datagram whose header parses. This happens before quic-go has authenticated a single byte of the payload:

```go
	c.remember(client, upstream) // ← runs for garbage payloads too
	return n, client, true
```

The last write wins. `remember` at `packetconnwrapper.go:208` overwrites the route without any condition:

```go
	c.peers[key] = proxiedPeer{proxy: proxy, lastSeen: now}
```

quic-go always sees the same client address, so it never treats this as a migration and never validates the new path. The wrapper has taken over that job with no check at all. A finder ran it with two allowed proxies:
1. A real datagram for client C arrives through proxy B.
2. A datagram with a garbage payload, whose header names C, arrives through proxy A.
3. Result: `reply for legit client (via B=10.0.0.9:1) written to 10.0.0.1:1`.

The attacker only has to spoof C's address toward proxy A, so restricting the port to the proxies does not help. With `fallback_policy use` and no allow list, any internet host can do it. The same flapping also happens with no attacker, behind anycast or failover proxies that see one client address.

> 🔧 **Fix:** a datagram that QUIC would reject cannot change where an existing client's replies go; the single-proxy flow and the proxy-to-proxy failover a client actually makes keep working.

---

### 🟡 3 · When the client table is full, replies skip the proxy and every new client triggers a full-table scan under the lock

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` · At more than 65536 clients in five minutes, new clients' handshakes fail, Caddy sends packets to any address a header names, and every datagram from a new client pays for an O(65536) scan.

When the table is full of fresh entries, the prune condition is true for every datagram from an unknown client, but nothing gets deleted. The client is then not remembered, yet `process` still reports it to quic-go as the source:

```go
	if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL {
		for k, peer := range c.peers { // ← full scan, under c.mu, on every such datagram
			if now.Sub(peer.lastSeen) > proxiedPeerTTL {
				delete(c.peers, k)
			}
		}
		c.lastPrune = now
	}
	if !known && len(c.peers) >= maxProxiedPeers {
		return // ← client not remembered; WriteTo will send to it directly
	}
```

The test at `packetconnwrapper_test.go:204` makes this direct send the required behavior:

```go
	if fake.out[0].addr.String() != testClient.String() {
		t.Fatalf("reply to an unremembered client went to %v", fake.out[0].addr)
	}
```

Two consequences, both run by a finder:
- A reply for a new client at 192.0.2.77:53 went straight to that address instead of to proxy 10.0.0.1:40000. A real client behind the proxy ignores such replies, and the named address becomes a reflection target.
- 1000 datagrams from unknown clients took 443 ms while the table was full. That is about 0.44 ms each, holding the mutex that `WriteTo` also takes.

> 🔧 **Fix:** a proxied client that cannot be remembered is never answered at its header address, and the overflow path costs the same per datagram as the normal path; clients already in the table keep being served.

---

### 🟡 4 · Dropped datagrams leave no trace, so a wrong allow list or a bad proxy shows up only as HTTP/3 going dead

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:150` · An operator who misconfigures the wrapper gets silent HTTP/3 failure and nothing in the logs.

All four drop paths in `process` discard the reason:

```go
	policy, err := upstreamPolicy(upstream, c.wrapper.allow, c.wrapper.deny, c.wrapper.FallbackPolicy)
	if err != nil {
		return 0, nil, false // ← err discarded
	}
```

The same is true for REQUIRE without a header (`:160`) and for a malformed or rejected header (`:165`). The package has no logger: `Provision(ctx caddy.Context)` never calls `ctx.Logger()`. The repo's `AGENTS.md` asks modules to log through the logger from that context. On TCP, the same misconfiguration still produces an error from `Accept` or `Read`. On UDP, `ReadFrom` loops past the drop and nobody learns that the operation failed.

> 🔧 **Fix:** every drop is observable to the operator with its reason and the upstream address, at a volume a datagram flood cannot turn into log spam; accepted datagrams produce no output.

---

### 🟡 5 · The allow/deny/fallback config now exists in two copies, while only the policy decision was shared

`modules/caddyhttp/proxyprotocol/module.go:89` · The next change to this config, such as bare IPs or `private_ranges`, has to be made twice, and the two wrappers can drift apart.

The new Caddyfile parser at `module.go:89` copies the listener wrapper's parser minus the `timeout` case:

```go
func (w *PacketConnWrapper) UnmarshalCaddyfile(d *caddyfile.Dispenser) error {
	d.Next() // consume wrapper name

	// No same-line options are supported
	if d.NextArg() {
		return d.ArgErr()
	}
```

The original, at `module.go:42`:

```go
func (w *ListenerWrapper) UnmarshalCaddyfile(d *caddyfile.Dispenser) error {
	d.Next() // consume wrapper name

	// No same-line options are supported
	if d.NextArg() {
		return d.ArgErr()
	}
```

Two more pieces are copied as well:
- The CIDR parsing in `Provision` (`packetconnwrapper.go:77` and `listenerwrapper.go:89`).
- The `Allow`/`Deny`/`FallbackPolicy` fields with their docs. The copied docs already differ: the new `FallbackPolicy` doc lacks the old one's note that the field takes a string.

> 🔧 **Fix:** the allow/deny/fallback config is parsed, provisioned and documented in one place shared by both wrappers, and both keep accepting today's JSON and Caddyfile.

---

### 🟡 6 · Pruning, Provision, the shared policy and the edge branches have no test

`packetconnwrapper.go`, `module.go` and `listenerwrapper.go` change, and no test reaches these cases. A finder changed each behavior on purpose, one at a time. The four new tests caught only one of 17 such changes, plus a second control.

| Case | Input | Expected |
|---|---|---|
| `Provision` is never called by the tests (`wrapForTest` parses the CIDRs itself) | `Provision` with `deny 10.0.0.0/8`, then a datagram with a header from 10.0.0.1; separately, `allow not-a-cidr` | the datagram is dropped; `Provision` returns an error |
| entries expire after the TTL | an entry and `lastPrune` both 10 minutes old, then a new client | the stale entry is gone |
| a full table takes new clients again once entries expire | 65536 expired entries, then a new client | the new client is remembered |
| a known client is refreshed when the table is full | table full, a known client arrives through a new proxy | its route and `lastSeen` are updated |
| the IPv4-mapped key matches the plain form | remember with a 16-byte IP, `WriteTo` the 4-byte form | the reply goes to the proxy |
| deny wins over allow (shared with the TCP wrapper) | `allow 10.0.0.0/8`, `deny 10.0.0.1/32`, a datagram from 10.0.0.1 | the datagram is dropped |
| `fallback_policy reject` itself, not through the deny list | `FallbackPolicy: PolicyREJECT`, a datagram with a header | the datagram is dropped |
| a header with TCP as its transport | a v2 header with `TCPv4` | reported source is the client as `*net.UDPAddr`; the reply goes to the proxy |
| ReadFrom and WriteTo running concurrently | `process` on one goroutine, `WriteTo` on another, run with `-race` | no data race, which a test without the mutex reports |
| buffer sizes reach the socket through `Unwrap` | a conn that implements `Unwrap()` around one that implements `SetReadBuffer` | the inner conn receives the size; with no inner method, `errors.ErrUnsupported` is returned |
| Caddyfile error branches | `proxy_protocol foo`; `bogus`; `fallback_policy` with no value; `fallback_policy nope` | each returns an error |
| the TCP `ListenerWrapper` through the extracted `upstreamPolicy` | the TCP wrapper with a deny list, a connection from a denied IP | the connection's PROXY header is rejected |

> 🔧 **Fix:** each row has a test that goes red when that behavior is reverted, and the four existing tests keep passing.

---

Out of scope, but look at these:
- Once any packet conn wrapper is configured, `ListenQUIC` gives quic-go a conn without `SyscallConn` or OOB support. That turns off ECN, GSO, the DF bit and the Linux `RCVBUFFORCE` fallback. This contradicts the comment at `packetconnwrapper.go:224` saying buffers are sized "as it does when no wrapper is configured".
- `allow` and `deny` take only CIDRs, with no bare IPs and no `private_ranges`, unlike `caddyhttp.CIDRExpressionToPrefix`.
- The reload behavior is already called out in your description: the pooled listener keeps the first wrapper and its allow list. It was not raised again here.
