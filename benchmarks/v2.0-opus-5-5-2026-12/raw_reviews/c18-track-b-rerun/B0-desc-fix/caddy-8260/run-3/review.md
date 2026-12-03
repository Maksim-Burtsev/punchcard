## 🟠 Ship after #1.

Finding #1 must be fixed before merge. Once 65,536 clients are in the reply table, the wrapper still accepts datagrams from new clients but sends its replies straight to the address in their header. Findings #2–#5 can be fixed in this PR or later.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | A full peer table sends replies to the address in the header, bypassing the proxy | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` |
| 2 | 🟡 DESIGN | Once the table is full, every datagram from a new client scans all 65,536 entries while holding the lock that every write needs | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` |
| 3 | 🟡 DESIGN | Replies are routed by client address alone, so two paths that share a client address share one route | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:212` |
| 4 | 🟡 DESIGN | The header uses part of quic-go's 1452-byte read buffer, so full-size client packets are cut short and dropped | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:132` |
| 5 | 🟡 DESIGN | The allow/deny parsing now exists in three copies, and the tests use the copy that production never runs | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:78` |
| 6 | 🟡 DESIGN | Policy precedence, pruning, `Provision` and the Caddyfile error paths have no test | `modules/caddyhttp/proxyprotocol/` |

---

### 🔴 1 · A full peer table sends replies to the address in the header, bypassing the proxy

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:182` · Once the table is full, new clients behind the proxy cannot connect over HTTP/3, and Caddy sends handshake packets to whatever address a header names.

`process` always reports the client address from the header, whether or not `remember` managed to store it:

```go
	c.remember(client, upstream)
	return n, client, true
```

When the table is full, `remember` returns without storing anything (`packetconnwrapper.go:205`):

```go
	if !known && len(c.peers) >= maxProxiedPeers {
		return
	}
```

quic-go then replies to that address. `WriteTo` finds no entry for it and sends the reply as-is (`packetconnwrapper.go:212`):

```go
func (c *packetConn) WriteTo(p []byte, addr net.Addr) (int, error) {
	if udpAddr, ok := addr.(*net.UDPAddr); ok {
		c.mu.Lock()
		peer, ok := c.peers[peerKey(udpAddr)]
		c.mu.Unlock()
		if ok {
			addr = peer.proxy
		} // ← table full: addr stays the address from the header
	}
	return c.PacketConn.WriteTo(p, addr)
}
```

The new test doesn't catch this; it pins it as intended behavior. `TestPacketConnWrapperBoundsRememberedClients` fails unless the reply goes straight to the client (`packetconnwrapper_test.go:204`):

```go
	if fake.out[0].addr.String() != testClient.String() {
		t.Fatalf("reply to an unremembered client went to %v", fake.out[0].addr)
```

I ran a probe that filled the table and then received a datagram from a new proxied client. It printed `WriteTo(victim) sent to 9.9.0.5:1`, which is the client's address, not the proxy's `10.0.0.1:9999`.

Filling the table takes 65,536 distinct client address:port pairs within five minutes. A busy server can get there with real traffic, and one client sending through the trusted proxy from many source ports can do it without forging anything. After that, real clients get replies from Caddy's own IP, which their sockets connected to the proxy discard. With a forged header, Caddy sends handshake responses (and the larger response amplification that comes with them) to an address the attacker picks. The description says the cap means "forged source addresses cannot grow the table without bound". That is true, but the overflow branch turns the cap into a way to get around the proxy.

> 🔧 **Fix:** the wrapper must never report a client address it cannot route back through the proxy, so a datagram whose route can't be stored is dropped instead of accepted. Datagrams from clients already in the table, and replies to them, must keep working while the table is full. The bounds test should then assert that nothing is sent directly to the client.

---

### 🟡 2 · Once the table is full, every datagram from a new client scans all 65,536 entries while holding the lock that every write needs

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` · Any client sending through the trusted proxy can slow down the HTTP/3 listener for everyone, without forging anything.

The prune condition in `remember` is true for every unknown key while the table is full. Updating `lastPrune` does not stop the next scan:

```go
	if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL {
		for k, peer := range c.peers {
			if now.Sub(peer.lastSeen) > proxiedPeerTTL {
				delete(c.peers, k)
			}
		}
		c.lastPrune = now
	}
```

The scan holds `c.mu`. Every `WriteTo`, from every connection, takes the same lock. The probe measured `per new-key datagram when full: 451.103µs; len=65536`. quic-go reads from a single goroutine, so the listener can then take in only about 2,200 datagrams a second in total.

> 🔧 **Fix:** handling a datagram while the table is full must cost about the same however full the table is, and writes must never wait on a full scan. Expired entries must still be removed.

---

### 🟡 3 · Replies are routed by client address alone, so two paths that share a client address share one route

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:212` · When two paths share a client address, the most recent datagram decides where replies for both of them go.

`WriteTo` looks up the route by `peerKey(udpAddr)`, which is only the client's IP and port. The proxy the datagram came through is not part of the key. quic-go's `addrsEqual` compares only IP and port as well, so neither layer notices when the route changes. The same IP:port reaching Caddy through two proxies (two load-balancer addresses, or a NAT that reuses ports per destination) causes both connections' replies to go to whichever proxy spoke last. The other connection stalls.

A client that connects directly, from an address a proxied header has also claimed, has its replies sent to the proxy. That lasts until the entry has gone unused for the 5-minute TTL and a later prune removes it.

> 🔧 **Fix:** a reply must go back through the proxy that relayed the datagram it answers, so each proxy-and-client pair needs its own route. A direct client's replies must never be redirected by a proxied header.

---

### 🟡 4 · The header uses part of quic-go's 1452-byte read buffer, so full-size client packets are cut short and dropped

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:132` · Client packets larger than about 1424 bytes (IPv4) or 1400 bytes (IPv6) are silently lost.

The wrapper reads the whole datagram, header included, into the buffer quic-go passes in:

```go
		n, addr, err := c.PacketConn.ReadFrom(p)
```

quic-go sizes that buffer for the QUIC payload alone (`quic-go@v0.63.0/sys_conn.go:121`):

```go
	buffer.Data = buffer.Data[:protocol.MaxPacketBufferSize]
	n, addr, err := c.ReadFrom(buffer.Data)
```

`MaxPacketBufferSize` is 1452. A PROXY v2 header adds 28 bytes for IPv4 or 52 bytes for IPv6, so the end of a full-size packet doesn't fit. `ParseUDPDatagram` still accepts the shortened datagram, and quic-go then drops it because it fails decryption. Clients' path MTU probes near 1452 bytes always fail. A client whose Initial is larger than the reduced limit cannot complete a handshake through the proxy at all.

> 🔧 **Fix:** the wrapper must deliver the full QUIC payload of any datagram up to quic-go's 1452-byte limit, whatever the header size. Datagrams it does cut short should be counted or logged, not passed on as if they were whole.

---

### 🟡 5 · The allow/deny parsing now exists in three copies, and the tests use the copy that production never runs

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:78` · `PacketConnWrapper.Provision` has no test, and a change to how allow/deny entries are parsed now has to be made in three places.

The decision logic was moved into the shared `upstreamPolicy`, but the CIDR parsing was copied. The new `Provision` at `packetconnwrapper.go:78`:

```go
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)
		if err != nil {
			return err
		}
		pp.allow = append(pp.allow, ipnet)
	}
```

The existing `ListenerWrapper.Provision` at `listenerwrapper.go:90`:

```go
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)
		if err != nil {
			return err
		}
		pp.allow = append(pp.allow, ipnet)
	}
```

A third copy is in the test helper `wrapForTest` at `packetconnwrapper_test.go:62`:

```go
	for _, cidr := range w.Allow {
		w.allow = append(w.allow, netip.MustParsePrefix(cidr))
	}
```

The tests never call `Provision`. One finder broke `Provision` on purpose so that allow entries were written into the deny list, and every test still passed. `UnmarshalCaddyfile` at `module.go:89` is also the listener's parser with `timeout` removed. Without a shared parser, the third copy is already here.

> 🔧 **Fix:** allow/deny parsing and the shared Caddyfile options should live in one place used by both wrappers. The tests should set up the wrapper through that same path, and the TCP listener wrapper must keep behaving exactly as it does now.

---

### 🟡 6 · Policy precedence, pruning, `Provision` and the Caddyfile error paths have no test

The changes in `packetconnwrapper.go`, `module.go` and the extracted `upstreamPolicy` in `listenerwrapper.go` leave these cases untested. One finder deliberately broke each of them in a throwaway copy, and every test still passed:

| Case | Input | Expected |
|---|---|---|
| deny takes precedence over allow | `Allow 10.0.0.0/8`, `Deny 10.0.0.1/32`, a datagram with a header from `10.0.0.1` | the datagram is dropped |
| SKIP with a header present | `FallbackPolicy: PolicySKIP`, a datagram with a header | the payload still holds the header bytes and the source is the proxy |
| idle entries are pruned | an entry last seen more than 5 minutes ago, with the last prune also older, then a new client is remembered | the old entry is gone and replies to it go out directly |
| IPv4 and IPv4-in-IPv6 forms of the same client | remember a client given as a 4-byte IP, write to it as a 16-byte IP | the reply goes to the proxy |
| v1 header with a TCP source address | a `TCP4` header from an allowed proxy | the client address is reported and replies go to the proxy |
| unix upstream is trusted | upstream `&net.UnixAddr{Net: "unixgram"}`, a datagram with a header, no allow list | the address from the header is used |
| policy error | an upstream whose `String()` doesn't parse as an IP and port | the datagram is dropped |
| `Provision` | `Allow: ["10.0.0.0/8"]` set up through `Provision`, and separately `Allow: ["bogus"]` | the client address is reported for the first; an error for the second |
| Caddyfile errors | an unknown subdirective, `fallback_policy nope`, `fallback_policy` with no argument | each fails to adapt |
| buffer pass-through | a fake socket that implements `SetReadBuffer`, behind a wrapper with `Unwrap` | the call reaches the fake; a socket without the method gets `errors.ErrUnsupported` |

> 🔧 **Fix:** each row needs a test that fails when the behavior it covers is reverted. The existing policy and reply-routing tests must keep their assertions.

Out of scope, but look at these. Any packet conn wrapper turns off quic-go's ECN, GSO and server-side path MTU discovery, because `ListenQUIC` only unwraps to the raw socket when no wrappers are configured. Wrappers are also fixed when the shared QUIC listener is first created, so an `allow` change made on reload does not apply to HTTP/3. The description already notes the reload behavior.
