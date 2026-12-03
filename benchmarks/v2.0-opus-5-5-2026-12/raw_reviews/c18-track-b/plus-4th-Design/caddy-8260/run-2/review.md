## 🟠 Ship after #1.

#1 must be fixed before merge: once the client table fills, the HTTP/3 read loop stalls and new clients' handshakes fail. #2–#6 can land in this PR or soon after.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | A full client table stalls the HTTP/3 read loop and breaks every new client's handshake | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:196` |
| 2 | 🟡 DESIGN | Any USE-trusted header can take over replies meant for a different client | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` |
| 3 | 🟡 DESIGN | The PROXY header uses up quic-go's 1452-byte read buffer, so full-size client packets are cut short without any error | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:132` |
| 4 | 🟡 DESIGN | Every dropped datagram vanishes without a trace, so a wrong allow list looks like dead HTTP/3 | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:150` |
| 5 | 🟡 DESIGN | The PROXY policy config now exists as two hand-kept copies | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` |
| 6 | 🟡 DESIGN | The new wrapper's edge cases have no test | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go` |

---

### 🔴 1 · A full client table stalls the HTTP/3 read loop and breaks every new client's handshake

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:196` · Once 65,536 live clients are in the table, the whole HTTP/3 listener slows to about 2,000 new-client datagrams a second, and the new clients can't complete a handshake.

The capacity check in `remember` at `packetconnwrapper.go:196` runs a full scan whenever the table is full and the client is new. `lastPrune` does not limit this branch:

```go
	_, known := c.peers[key]
	if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL {
		for k, peer := range c.peers {          // ← 65,536 entries, under c.mu, per datagram
			if now.Sub(peer.lastSeen) > proxiedPeerTTL {
				delete(c.peers, k)
			}
		}
		c.lastPrune = now
	}
	if !known && len(c.peers) >= maxProxiedPeers {
		return                                   // ← client not stored...
	}
```

I ran a probe against this commit that filled the table and then sent 2,000 new clients:

```
probe_full_test.go:30: per unknown-client datagram: full table 440.628µs, near-empty table 78ns
```

The scan runs on quic-go's single read goroutine. `WriteTo` takes the same `c.mu`, so sends stall too. Two finders measured the same thing independently (482µs and 595µs).

After the early return, `process` at `packetconnwrapper.go:182` still reports the client address. quic-go replies to that address, `WriteTo` finds no entry, and the reply goes straight to the client instead of back through the proxy. The client ignores it because it is talking to the proxy. `TestPacketConnWrapperBoundsRememberedClients` currently asserts this behaviour.

A single client behind the allowed proxy can fill the table within the 5-minute TTL by cycling through source ports. A busy site can also reach 65,536 client ip:port pairs in five minutes with ordinary traffic.

> 🔧 **Fix:** a datagram must cost bounded work even when the table is full, and a client that can't be remembered must never be reported with an address that replies can't reach. Clients already in the table must keep routing through their proxy.

---

### 🟡 2 · Any USE-trusted header can take over replies meant for a different client

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` · A sender whose header is trusted can name another peer's address and receive that peer's replies, which cuts the peer off.

`process` stores the header's client address as soon as the header parses, before quic-go has looked at the payload:

```go
	c.remember(client, upstream)
	return n, client, true
```

The table is shared by everything on the socket and keyed only by client address, and the last writer wins. `WriteTo` at `packetconnwrapper.go:212` then redirects any reply whose destination matches a key:

```go
func (c *packetConn) WriteTo(p []byte, addr net.Addr) (int, error) {
	if udpAddr, ok := addr.(*net.UDPAddr); ok {
		c.mu.Lock()
		peer, ok := c.peers[peerKey(udpAddr)]   // ← keyed by the claimed address alone
		c.mu.Unlock()
		if ok {
			addr = peer.proxy                   // ← a direct client's replies now go elsewhere
		}
	}
```

Two finders reproduced it with probes against this commit. One printed `reply to direct client 198.51.100.9:5555 actually sent to 192.0.2.66:1`. The other sent a junk payload under a header claiming a live client's address and printed `HIJACK: reply for 203.0.113.7:4433 sent to 198.51.100.66:9999`.

Over TCP, a header only changes the `RemoteAddr` of the connection it arrived on. Here, one datagram changes routing for a peer it never belonged to. The PR description warns that client addresses can be forged. It does not say that a forged address also takes over another peer's replies, and that this needs no IP spoofing at all with `fallback_policy use`.

> 🔧 **Fix:** a header may only decide routing for traffic from its own upstream. One upstream's claim must not take over a direct client or another proxy's client. Replies to a legitimately proxied client must keep going to its proxy.

---

### 🟡 3 · The PROXY header uses up quic-go's 1452-byte read buffer, so full-size client packets are cut short without any error

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:132` · Client packets close to the size the server advertises arrive truncated and fail decryption, so every larger datagram a client sends is lost.

`ReadFrom` reads straight into the buffer quic-go passes in:

```go
		n, addr, err := c.PacketConn.ReadFrom(p)
```

Because the wrapper is not a `*net.UDPConn`, quic-go v0.63.0 uses `basicConn`, which caps that buffer (`sys_conn.go:121`):

```go
	buffer.Data = buffer.Data[:protocol.MaxPacketBufferSize]
	n, addr, err := c.ReadFrom(buffer.Data)
```

`MaxPacketBufferSize` is 1452. The proxy adds a 28-byte (IPv4) or 52-byte (IPv6) header, plus any TLVs, on top of a QUIC packet that can itself be 1452 bytes. A finder's probe against this commit printed `TRUNC: sent datagram 1504 (payload 1452), got n=1400 addr=[2001:db8::7]:4433 err=<nil>`.

The header still parses, so the short payload reaches quic-go and is dropped as undecryptable. Clients that probe path MTU will settle on smaller packets. Clients that send full-size packets without probing will lose them.

> 🔧 **Fix:** a datagram of the full advertised QUIC size plus its PROXY header must reach quic-go whole, or be dropped visibly. Small datagrams must keep passing unchanged.

---

### 🟡 4 · Every dropped datagram vanishes without a trace, so a wrong allow list looks like dead HTTP/3

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:150` · An operator who sets `fallback_policy require` behind the wrong CIDR, or whose proxy sends bad headers, gets an HTTP/3 port that never answers and nothing in the logs.

`process` turns each failure into `ok=false`, and `ReadFrom` keeps looping:

```go
	policy, err := upstreamPolicy(upstream, c.wrapper.allow, c.wrapper.deny, c.wrapper.FallbackPolicy)
	if err != nil {
		return 0, nil, false   // ← error dropped
	}
```

Malformed headers and REQUIRE/REJECT drops at `packetconnwrapper.go:159-167` are discarded the same way. `Provision` ignores `ctx`, and the module has no logger. The repository's `AGENTS.md` asks modules to log through `ctx.Logger()`. The TCP wrapper returns the same `upstreamPolicy` error from `Accept`, so there the failure is visible.

> 🔧 **Fix:** each drop reason (policy error, malformed header, REQUIRE, REJECT) leaves an operator-visible signal, rate-limited or at debug level. Accepted datagrams must not pay for it.

---

### 🟡 5 · The PROXY policy config now exists as two hand-kept copies

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` · Any change to how `allow`/`deny`/`fallback_policy` are parsed or provisioned (bare IPs, `private_ranges`, better errors) now has to be made twice. Missing one copy makes TCP and UDP behave differently under the same Caddyfile.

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

The existing one at `listenerwrapper.go:89`:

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

The same holds for the `Allow`/`Deny`/`FallbackPolicy` fields and for the `allow`/`deny`/`fallback_policy` cases in `UnmarshalCaddyfile` (`module.go:42` and `module.go:89`). The field docs have already drifted apart. Pulling out `upstreamPolicy` shared the decision but left the config that feeds it duplicated.

> 🔧 **Fix:** the allow/deny/fallback config, its provisioning and its Caddyfile parsing each live in one place that both wrappers use. Both wrappers must keep accepting today's JSON and Caddyfile unchanged.

---

### 🟡 6 · The new wrapper's edge cases have no test

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go` and `module.go` change, and no test reaches these cases. A finder mutated each of the branches below and all four shipped tests still passed. `wrapForTest` re-implements `Provision` instead of calling it.

| Case | Input | Expected |
|---|---|---|
| SKIP with a header | `FallbackPolicy: SKIP`, a datagram that carries a PROXY header | the raw bytes, header included, are reported from the proxy's address. The current SKIP case only feeds a plain datagram |
| `Provision` | `Deny: ["10.0.0.0/8"]`; `Allow: ["bogus"]` | `deny` is populated; the invalid CIDR returns an error |
| TTL prune | entry with `lastSeen` older than 5 min, `lastPrune` older than 5 min, then a new client | the stale entry is removed |
| Re-learning a known client | a known client later seen through a second proxy | `WriteTo` goes to the second proxy |
| Buffer forwarding | a wrapped conn exposing `Unwrap()` whose inner conn has `SetReadBuffer`; a bare conn | the call reaches the inner conn; the bare conn returns `errors.ErrUnsupported` |
| Header address forms | a v1 `PROXY TCP4` header (`*net.TCPAddr`); a UDPv6 header; remember with a 16-byte IP, write back with the 4-byte form | each is reported as the client address, and replies go to the proxy |
| Caddyfile errors | `proxy_protocol { bogus }`, a same-line argument, `fallback_policy` with no argument or an invalid one | each returns a parse error |

> 🔧 **Fix:** each row has a test that fails with its branch reverted, and the four existing tests keep passing.

---

Out of scope, but worth knowing:
- Any packet conn wrapper (from #7180) makes quic-go drop ECN, GSO and path-MTU discovery because the wrapper is not a `*net.UDPConn`.
- The reload freeze of the wrapper config inside the pooled QUIC listener is already acknowledged in the PR description.
