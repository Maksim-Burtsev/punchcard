## 🟠 Ship after #1.

Finding #1 must be fixed before merge. Once the client table is full, Caddy sends replies straight to each new client's address and skips the proxy. #2 and #3 are design faults that are cheaper to fix now than after the docs ship, and #4 lists the cases no test covers.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | When the client table is full, replies skip the proxy and go straight to whatever address the header claimed | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:205` |
| 2 | 🟡 DESIGN | One header claiming an address already in use takes over that client's replies | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:191` |
| 3 | 🟡 DESIGN | Datagrams near quic-go's packet size get silently cut short by the header overhead | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:130` |
| 4 | 🟡 DESIGN | Provisioning, expiry and most policy branches have no test | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go` |

---

### 🔴 1 · When the client table is full, replies skip the proxy and go straight to whatever address the header claimed

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:205` · Once 65,536 client addresses have been seen inside five minutes, every new proxied client's handshake fails. Caddy also starts sending QUIC responses from its own IP to any address a trusted header names.

When the table is full, `remember` in `packetconnwrapper.go:205` refuses to store the new client and gives no signal back:

```go
	if !known && len(c.peers) >= maxProxiedPeers {
		return   // ← nothing stored, and the caller is not told
	}
```

`process` in `packetconnwrapper.go:182` ignores that and still reports the header's address to quic-go:

```go
	c.remember(client, upstream)
	return n, client, true   // ← client address reported even if it was not remembered
```

`WriteTo` in `packetconnwrapper.go:213` then finds no entry and sends to that client address directly, from Caddy's own socket:

```go
	if udpAddr, ok := addr.(*net.UDPAddr); ok {
		c.mu.Lock()
		peer, ok := c.peers[peerKey(udpAddr)]
		c.mu.Unlock()
		if ok {
			addr = peer.proxy
		}
	}
	return c.PacketConn.WriteTo(p, addr)   // ← not found: goes straight to the claimed address
```

A pass 1 experiment filled the table, read one proxied datagram and replied. It printed `reported 203.0.113.7:4433 reply went to: 203.0.113.7:4433`, not the proxy `10.0.0.1:40000`. A client behind the relay never accepts packets from Caddy's IP, so its handshake fails while the table stays full. Each QUIC connection uses a new client port, so about 220 new connections per second through one load balancer is enough to fill it.

The same full-table state has two more effects:
- The prune condition at `:197` is true for every datagram from a new client. The reader goroutine therefore scans all 65,536 entries while holding the lock that `WriteTo` also needs, measured at about 518µs per datagram.
- `TestPacketConnWrapperBoundsRememberedClients` treats the direct send as the intended behavior, at `packetconnwrapper_test.go:204`:

```go
	if fake.out[0].addr.String() != testClient.String() {
		t.Fatalf("reply to an unremembered client went to %v", fake.out[0].addr)
```

> 🔧 **Fix:** A client the table cannot record must never be reported to quic-go under the header's address. Either drop the datagram or keep the proxy's address. A full table must not cost a full scan per datagram. Clients already in the table must keep routing through their proxy, and the test must assert the new behavior instead of the direct send.

---

### 🟡 2 · One header claiming an address already in use takes over that client's replies

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:191` · A header naming an address that already has a live connection silently moves that connection's replies to whoever sent the header. The connection then stalls until it times out.

The table in `packetconnwrapper.go:191` is keyed only by the claimed client address, and the last datagram to arrive wins:

```go
func (c *packetConn) remember(client *net.UDPAddr, proxy net.Addr) {
	key := peerKey(client)
...
	c.peers[key] = proxiedPeer{proxy: proxy, lastSeen: now}   // ← any accepted header overwrites the entry
```

Datagrams without a header never clear or check that entry; at `:163` they pass straight through. A direct client, or a client relayed by a second proxy, therefore loses its replies as soon as one accepted header claims its address. The header's payload can be junk, because the table is updated before quic-go ever sees the packet.

A pass 1 experiment showed this with a direct client 198.51.100.9:5555 and an upstream 192.0.2.66:6666 whose header claimed that address. The run printed `reply to direct client went to: 192.0.2.66:6666`. That run used `fallback_policy USE`, where any sender is trusted. With an `allow` list, the same thing happens when two proxies relay clients with the same address (both private or behind carrier-grade NAT), or when someone forges a source address inside the allowed range. The description's warning only says forged sources can choose their own reported address, not that they can redirect other clients' traffic.

> 🔧 **Fix:** A header must not be able to move replies for an address already bound to a different upstream. Either key routing by upstream and client together, or refuse the conflicting header. Replies for a single proxy's own clients must keep reaching that proxy.

---

### 🟡 3 · Datagrams near quic-go's packet size get silently cut short by the header overhead

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:130` · Client packets larger than 1424 bytes (IPv4 header) or 1400 bytes (IPv6) are truncated and fail decryption with no error anywhere. Clients that send large packets without probing first can never complete a handshake.

The wrapper reads into the buffer quic-go hands it, at `packetconnwrapper.go:130`:

```go
func (c *packetConn) ReadFrom(p []byte) (int, net.Addr, error) {
	for {
		n, addr, err := c.PacketConn.ReadFrom(p)   // ← p is quic-go's 1452-byte buffer, the header must also fit in it
```

quic-go's `basicConn.ReadPacket` in `sys_conn.go:119` sizes that buffer to the payload limit it also promises to clients (`MaxUDPPayloadSize: protocol.MaxPacketBufferSize`, `connection.go:336`):

```go
	// The packet size should not exceed protocol.MaxPacketBufferSize bytes
	// If it does, we only read a truncated packet, which will then end up undecryptable
	buffer.Data = buffer.Data[:protocol.MaxPacketBufferSize]
```

The PROXY v2 header adds 28 bytes for IPv4 and 52 for IPv6 before the QUIC payload. A pass 1 experiment sent a 1452-byte payload with its header and got `delivered 1424 ... <nil>`. The header still parsed, so the shortened payload was passed on as valid.

> 🔧 **Fix:** A datagram that the header overhead pushed past the buffer must be detected and dropped, or the payload size Caddy advertises must leave room for the header. The limit must also be written into the module docs. Datagrams that fit must keep working unchanged.

---

### 🟡 4 · Provisioning, expiry and most policy branches have no test

None of the tests reach these cases in `packetconnwrapper.go`, `module.go` or the refactored `listenerwrapper.go`. Pass 3 broke each one in a scratch copy, and all four new tests still passed.

| Case | Input | Expected |
|---|---|---|
| `Provision` parses the CIDRs (the tests parse them again in `wrapForTest` and never call it) | `Allow: ["10.0.0.0/33"]` | `Provision` returns an error |
| Expired entries are removed | an entry whose `lastSeen` is more than 5 minutes old, then one more `remember` | the old entry is gone, and replies to that client stop going to the old proxy |
| `fallback_policy reject` without a deny match | a datagram with a header from a sender in no list | it is dropped |
| `fallback_policy use` without an allow match | a datagram with a header from a sender in no list | it is reported with the header's address |
| SKIP leaves header bytes alone | a datagram with a header under SKIP | the header bytes are still in the payload, and the proxy's address is reported |
| Header whose source is a TCP address | a v2 header with `TCPv4` transport | the reported address and the reply routing match the UDP case |
| `SetReadBuffer`/`SetWriteBuffer` through `Unwrap` | a wrapped conn with an underlying `*net.UDPConn` | the call reaches the socket instead of returning `ErrUnsupported` |
| Caddyfile errors | an unknown subdirective, `fallback_policy` with no argument, an unknown policy name | each one is a parse error |

> 🔧 **Fix:** Each row needs a test that fails when the behavior it covers is broken. The four existing tests must keep passing.

---

Out of scope, but worth a look:
- The description already flags that `ListenQUIC` applies packet conn wrappers only when the pooled listener is first created. A reload therefore keeps the old allow/deny lists, a newly added wrapper never takes effect and a removed one stays active, which is now a security-relevant gap. The fix belongs in `listeners.go`.
- Any packet conn wrapper hides `SyscallConn` from quic-go, so path-MTU discovery, GSO, ECN and packet-info handling turn off. That comes from the shared wrapper design, not from this module.
