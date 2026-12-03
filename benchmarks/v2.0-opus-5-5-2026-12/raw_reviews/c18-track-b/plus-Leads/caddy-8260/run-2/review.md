## 🟠 Ship after #1.

Fix #1 before merge. Once the reply table is full, a single client behind the trusted proxy can break HTTP/3 for every new client that comes through the proxy. #2–#5 can follow, ideally in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | A full reply table sends replies straight to unvalidated header addresses | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:205` |
| 2 | 🟡 DESIGN | The reply route is keyed by client address alone, so one header can take over another peer's replies | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:212` |
| 3 | 🟡 DESIGN | The PROXY header overhead truncates full-size datagrams, which still count as successful reads | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:130` |
| 4 | 🟡 DESIGN | The allow/deny/fallback config is now parsed in two copies | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` |
| 5 | 🟡 DESIGN | The new wrapper's provisioning, edge branches and buffer forwarding are untested | `modules/caddyhttp/proxyprotocol/` |

---

### 🔴 1 · A full reply table sends replies straight to unvalidated header addresses

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:205` · When the table is full, new clients behind the proxy can't complete a handshake, and Caddy sends QUIC Initials to whatever IP the header names.

`remember` stops storing new entries once the map holds 65536 clients:

```go
	if !known && len(c.peers) >= maxProxiedPeers {
		return   // ← nothing recorded…
	}
	c.peers[key] = proxiedPeer{proxy: proxy, lastSeen: now}
```

`process` ignores that outcome and still tells quic-go the datagram came from the header's client address (`packetconnwrapper.go:182`):

```go
	c.remember(client, upstream)
	return n, client, true   // ← …but the client address is still reported
```

`WriteTo` (`packetconnwrapper.go:212`) then finds no entry and writes to that address directly, not back through the proxy. A finder's experiment with a full map printed `full: read addr 203.0.113.7:4433 <nil> reply sent to 203.0.113.7:4433 len 65536`.

The key includes the port, so a single client behind the trusted proxy can fill the table by cycling about 65k source ports within 5 minutes. No spoofing is needed. Every new client after that is broken until entries expire. The bound was meant to protect against forged sources, but its overflow behaviour turns it into the outage.

> 🔧 **Fix:** every address reported to quic-go must have a recorded route back. When the client can't be recorded, the datagram is dropped or reported with the proxy's address, and clients that are already known keep working while the table is full.

---

### 🟡 2 · The reply route is keyed by client address alone, so one header can take over another peer's replies

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:212` · The last datagram to claim an address decides where all replies to that address go: a direct client, or a client behind another proxy, loses its connection.

`WriteTo` reroutes any address that appears in the shared map. It doesn't check which proxy, or whether the address ever came through a proxy at all:

```go
func (c *packetConn) WriteTo(p []byte, addr net.Addr) (int, error) {
	if udpAddr, ok := addr.(*net.UDPAddr); ok {
		c.mu.Lock()
		peer, ok := c.peers[peerKey(udpAddr)]   // ← keyed by claimed client only
		c.mu.Unlock()
		if ok {
			addr = peer.proxy
		}
	}
```

A finder ran two experiments. In the first, a header naming a direct client's address diverted that client's replies to the sender: `direct client 203.0.113.50:6000 reply sent to 198.51.100.66:7`. In the second, two proxies relayed the same client address, and the replies for proxy A's connection went to proxy B: `reply for conn A sent to 10.0.0.9:2`.

The TCP wrapper doesn't have this problem: there, a forged header can only change the address on the forger's own connection. Here, it redirects replies for someone else's address for up to 5 minutes. With `fallback_policy USE`, any internet host can do this. The PR description covers forged UDP sources, but not this cross-peer takeover.

> 🔧 **Fix:** a header can only redirect replies for traffic that the same proxy relays. A direct client's replies, and those of a client behind another proxy, keep going where they went before.

---

### 🟡 3 · The PROXY header overhead truncates full-size datagrams, which still count as successful reads

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:130` · A client packet that fits quic-go's buffer before the proxy adds its header is cut off after it, and the wrapper still returns a successful read.

The wrapper reads the whole datagram into the caller's buffer and only then strips the header:

```go
func (c *packetConn) ReadFrom(p []byte) (int, net.Addr, error) {
	for {
		n, addr, err := c.PacketConn.ReadFrom(p)   // ← header + payload must fit in len(p)
```

With a wrapper configured, quic-go v0.63.0 uses its basic read path, which hands in a fixed-size buffer (`sys_conn.go`, `basicConn.ReadPacket`):

```go
	buffer.Data = buffer.Data[:protocol.MaxPacketBufferSize]
	n, addr, err := c.ReadFrom(buffer.Data)
```

A finder sent a 1452-byte payload with a header (1480 bytes on the wire). The wrapper returned 1424 bytes with no error: `trunc: wire 1480 returned n 1424 203.0.113.7:4433 <nil>`. quic-go can't decrypt the result and drops it. The cost is the client's large path-MTU probes and any full-size packets it sends.

> 🔧 **Fix:** a payload that fits the caller's buffer once the header is stripped is delivered whole, and a datagram that can't fit is dropped rather than returned truncated.

---

### 🟡 4 · The allow/deny/fallback config is now parsed in two copies

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` · The decision logic is shared now, but the code that parses its inputs isn't, so a later change to the `allow` syntax has to be made twice or TCP and UDP will drift apart.

The new `Provision` at `packetconnwrapper.go:77`:

```go
func (pp *PacketConnWrapper) Provision(ctx caddy.Context) error {
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)
		if err != nil {
```

The existing one at `listenerwrapper.go:89`:

```go
func (pp *ListenerWrapper) Provision(ctx caddy.Context) error {
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)
		if err != nil {
```

The same applies to `UnmarshalCaddyfile` in `module.go`: the new parser repeats the TCP parser's `allow`/`deny`/`fallback_policy` handling and only leaves out `timeout`.

> 🔧 **Fix:** the allow/deny/fallback settings are parsed and provisioned in one place that both wrappers use, and the TCP wrapper's config and Caddyfile syntax stay the same.

---

### 🟡 5 · The new wrapper's provisioning, edge branches and buffer forwarding are untested

`packetconnwrapper.go`, `module.go` and `listenerwrapper.go` change, and no test reaches these cases. A finder replaced each branch below with a no-op, and the package tests plus `TestCaddyfileAdaptToJSON` still passed:

| Case | Input | Expected |
|---|---|---|
| `Provision` parses CIDRs (`wrapForTest` skips it and parses them itself) | `Allow: ["not-a-cidr"]`, and a valid list | an error for the bad entry; the valid prefixes are applied to datagrams |
| deny wins over an overlapping allow | `allow 10.0.0.0/8`, `deny 10.0.0.1/32`, header from 10.0.0.1 | the datagram is dropped |
| IPv4-mapped key normalisation | client remembered as `203.0.113.7`, `WriteTo` the `::ffff:203.0.113.7` form | the reply goes to the proxy |
| a v1 header or a v2 TCP-family header | `PROXY TCP4 …` from an allowed upstream | reported as the client address, with replies routed back |
| `SetReadBuffer`/`SetWriteBuffer` through the `Unwrap` chain | wrapper around a conn that has `Unwrap() net.PacketConn` | the call reaches the inner socket; `ErrUnsupported` when nothing implements it |
| TTL pruning | an entry older than 5 minutes, then a new `remember` | the stale entry is gone and a full table admits the new client |
| a unixgram sender with an address | a header datagram from `*net.UnixAddr{Net:"unixgram"}` with fallback REJECT | the header's client address is used (unix sockets are trusted) |
| Caddyfile error paths | `proxy_protocol foo`, an unknown subdirective, `fallback_policy bogus` | each is a parse error |

> 🔧 **Fix:** each row has a test that fails with the corresponding branch removed, and the existing policy and reply tests keep passing.

---

Out of scope, but worth knowing: with any packet conn wrapper, `ListenQUIC` hands quic-go the wrapper rather than the raw socket. quic-go then turns off path-MTU discovery and its ECN/GSO/batched reads (probe: `SyscallConn=false OOBCapable=false`). This module is the first in-tree wrapper to trigger that, so it's worth a sentence in the docs.
