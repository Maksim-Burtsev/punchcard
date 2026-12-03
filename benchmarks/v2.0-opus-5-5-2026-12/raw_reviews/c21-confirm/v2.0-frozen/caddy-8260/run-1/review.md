## 🟠 Ship after #1.

Finding #1 must be fixed before merge: once the reply table is full, replies skip the proxy and go to whatever address the header claimed. #2 to #4 can land in this PR or follow it.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | A full reply table sends replies straight to the address the header claims | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:205` |
| 2 | 🟡 DESIGN | Replies are routed by client address alone, so one header can redirect another peer's replies | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` |
| 3 | 🟡 DESIGN | The wrapped conn pushes quic-go into its degraded mode, and the header uses up its read buffer | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:119` |
| 4 | 🟡 DESIGN | The new policy, routing and config paths have no test that goes red | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go` |

---

### 🔴 1 · A full reply table sends replies straight to the address the header claims

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:205` · When the table is full, new clients behind the proxy can't complete a handshake. Caddy also sends QUIC handshake traffic from its own socket to any address a header names.

When the table already holds 65536 live entries, `remember` returns without storing anything:

```go
	if !known && len(c.peers) >= maxProxiedPeers {
		return   // ← the route to the proxy is never recorded
	}
	c.peers[key] = proxiedPeer{proxy: proxy, lastSeen: now}
```

`process` still hands quic-go the header's address (`return n, client, true` at line 183). `WriteTo` then finds no entry and writes to that address directly:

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
	return c.PacketConn.WriteTo(p, addr)   // ← no entry: sent to the claimed client, not the proxy
}
```

A probe in a throwaway worktree at the head commit filled the table and fed one more proxied datagram. It printed `reply for new client sent to 1.2.3.4:5555 (proxy is 10.0.0.1:40000)`.

You don't need an attacker to get here:
- Entries are only dropped by the 5-minute TTL, never when the connection closes.
- quic-go's default idle timeout is 30 s, since `ListenQUIC` sets no `MaxIdleTimeout`.
- So a proxy that brings in about 220 new client ports per second, sustained, fills the table.

While the table is full, every datagram from an unknown client also re-runs the 65536-entry prune loop at line 197 while holding `c.mu`, and `WriteTo` waits on that same lock. The probe measured 0.46–0.7 ms per datagram.

> 🔧 **Fix:** if a datagram's reply route can't be recorded, it must never be reported under the header's address, so replies only ever go to the proxy or to a real sender. Clients below the cap still get routed through their proxy.

---

### 🟡 2 · Replies are routed by client address alone, so one header can redirect another peer's replies

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` · A proxied header that claims the address of a direct client, or of a client that came in through another proxy, takes over that client's reply path for at least 5 minutes.

`process` records the claimed address with no check of whether that address is already a direct peer or is mapped to a different proxy:

```go
	c.remember(client, upstream)
	return n, client, true
```

`WriteTo` (shown in #1) looks up every `*net.UDPAddr` it writes to, including peers that never sent a header. So the route keyed by the header overrides the real sender.

A probe at the head commit printed `direct peer 203.0.113.50:5555 reply went to 10.0.0.1:40000` and `reply for client seen via A then B went to 10.0.0.9:40001`.

A direct client never calls `remember`, so it can never reclaim its own entry. The redirect lasts until the prune runs, and another header refreshes it. The description admits that a forged proxy source can *claim* any address. Taking over the replies of a peer that is really connected goes further than that, and the PR doesn't mention it.

> 🔧 **Fix:** a recorded route may only redirect replies for traffic that arrived through that proxy. A direct peer's replies always go to its own source address, and each proxied client's replies still go back through the proxy it last used.

---

### 🟡 3 · The wrapped conn pushes quic-go into its degraded mode, and the header uses up its read buffer

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:119` · Every HTTP/3 connection on a listener with this wrapper runs without path-MTU discovery, ECN, GSO or packet-info. Client packets near full size arrive truncated.

The wrapper's struct embeds `net.PacketConn` and adds only `SetReadBuffer`/`SetWriteBuffer`:

```go
type packetConn struct {
	net.PacketConn
	wrapper *PacketConnWrapper

	mu        sync.Mutex
	peers     map[netip.AddrPort]proxiedPeer
	lastPrune time.Time
}
```

quic-go v0.63.0 checks for richer interfaces in `sys_conn.go:97`. Without them it falls back to `basicConn`, and DF is never set because `SyscallConn` is missing:

```go
	c, ok := pc.(OOBCapablePacketConn)
	if !ok {
		utils.DefaultLogger.Infof("PacketConn is not a net.UDPConn. Disabling optimizations possible on UDP connections.")
		return &basicConn{PacketConn: pc, supportsDF: supportsDF}, nil
	}
```

`connection.go:990` starts MTU discovery only when `capabilities().DF` is true, so packets stay at 1200 bytes. Also, `basicConn` reads into a buffer capped at 1452 bytes (`sys_conn.go:121`), and that cap was sized for a bare QUIC packet. The PROXY header (28 bytes for IPv4) now eats into it. A probe printed `datagram len=1480 read=1452 payload delivered=1424 of 1452 ok=true`, which is a packet quic-go then fails to decrypt.

`ListenQUIC` already passes any wrapper through without unwrapping it. But this is the first in-tree `caddy.packetconns` module, so it's the first config that actually triggers all of this.

> 🔧 **Fix:** the wrapper either forwards the capabilities quic-go probes for while still stripping the header, or the docs and description state the degraded mode. In both cases a full-size client packet must reach quic-go whole.

---

### 🟡 4 · The new policy, routing and config paths have no test that goes red

`packetconnwrapper.go`, `module.go` and the refactored `upstreamPolicy` in `listenerwrapper.go` all change. Ten mutations of them, applied together in a throwaway worktree, left every package test green. No test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| deny overrides allow (shared with the TCP wrapper) | `allow 10.0.0.0/8`, `deny 10.0.0.1/32`, header from 10.0.0.1 | datagram dropped |
| `Provision` parses `Allow`/`Deny` | the wrapper built through `Provision`, not through `wrapForTest`'s `MustParsePrefix` | allowed proxy's header used; invalid CIDR returns an error |
| SKIP leaves headers alone | `fallback_policy skip` with a datagram that has a header | raw bytes, header included, from the proxy's address |
| upstream address that won't parse → drop | `&net.UDPAddr{Port: 1}` sending a plain datagram | dropped |
| a TCP-family header on UDP | a v2 TCPv4 header | client address reported and routed |
| IPv4-mapped key | remember with a 4-byte IP, `WriteTo` with the mapped 16-byte form | reply goes to the proxy |
| TTL prune | an entry older than 5 minutes, then a new datagram | entry removed; reply goes direct |
| a known peer refreshes while the table is full | full table, a datagram from an existing client through proxy B | reply goes to B |
| buffer sizing passes through the `Unwrap` chain | `SetReadBuffer` on a wrapped conn whose inner conn has `Unwrap` | reaches the innermost conn |
| Caddyfile errors | `fallback_policy bogus`, an argument on the same line, an unknown subdirective | adapt error (the harness supports error cases) |

> 🔧 **Fix:** each row gets a test that fails with the matching code reverted. The existing four tests and the adapt test keep passing.

---

Out of scope, but look at this: a numeric JSON `fallback_policy` such as `7` skips `UnmarshalText` and maps to `goproxy.USE` through the zero value of `policyToGoProxyPolicy`. That affects both wrappers and was already there before this change.
