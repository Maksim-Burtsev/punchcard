## 🟠 Reshape #1 before merge.

Replace the scan-on-full eviction in the client table with eviction that runs in constant time, then merge. Card #2 is a non-blocking cleanup.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Client table rescans every entry under the socket-wide lock once it is full | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` |
| 2 | 🟡 DESIGN NOTE | Allow/deny/fallback config and its parsing are copied from the listener wrapper | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` |

---

### 🟠 1 · Client table rescans every entry under the socket-wide lock once it is full

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` · *Principle:* **Ship the bound with anything that grows with traffic** — Michael Nygard (*Release It!*), Heather Adkins et al. (*Building Secure and Reliable Systems*).

The PR says the 65536 cap protects against forged source addresses, but under that attack the cap is what makes the HTTP/3 socket slow. The side table itself is needed. quic-go's `path_manager.go:200` and `token_generator.go:122` both type-assert `*net.UDPAddr`, so reply routing can't ride on a custom address type. The problem is how entries get removed. Once the table is full of recently seen entries, every datagram from a new client walks all 65536 entries while holding `c.mu`. That same lock is taken by every `ReadFrom` that goes through `remember` and by every `WriteTo`, so all HTTP/3 traffic on the socket waits behind the scan. After the scan, the new client is still turned away. Its replies then go straight to its own address instead of back through the proxy, until five minutes of idleness free a slot. Legitimate new clients lose exactly when the table is under attack.

In `packetconnwrapper.go:191-209`:

```go
c.mu.Lock()
defer c.mu.Unlock()
_, known := c.peers[key]
if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL {
	for k, peer := range c.peers {          // ← O(65536) walk, per unknown datagram once full
		if now.Sub(peer.lastSeen) > proxiedPeerTTL {
			delete(c.peers, k)
		}
	}
	c.lastPrune = now
}
if !known && len(c.peers) >= maxProxiedPeers {
	return                                  // ← newcomer rejected; replies bypass the proxy
}
```

`WriteTo` takes the same lock for every outgoing packet (`packetconnwrapper.go:212-216`):

```go
if udpAddr, ok := addr.(*net.UDPAddr); ok {
	c.mu.Lock()                             // ← every outgoing QUIC packet takes this lock
	peer, ok := c.peers[peerKey(udpAddr)]
```

> 🧭 **Alternative:** Keep the map key, but put the entries in recency order: map plus `container/list`, with each hit moved to the front. When the table is full, evict the oldest entry in O(1) instead of scanning and rejecting. TTL expiry then only needs to look at the back of the list, so the full-table walk under `c.mu` goes away. The cap still holds, and a new client always gets a slot. If a periodic sweep is still wanted, follow the house pattern in `modules/caddyhttp/reverseproxy/hosts.go:322-330`, which uses `lastSeen` plus a background cleaner instead of sweeping on the request path. Tie that goroutine to the conn's `Close`.

---

### 🟡 2 · Allow/deny/fallback config and its parsing are copied from the listener wrapper

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Dave Thomas & Andy Hunt (*The Pragmatic Programmer*).

The PR moved the policy decision into `upstreamPolicy`, but the rest of the trust configuration now exists twice in the same package: the `Allow`/`Deny`/`FallbackPolicy` fields, the CIDR parsing in `Provision`, and the Caddyfile block parser. The description promises that `allow`, `deny` and `fallback_policy` "work as in the `proxy_protocol` listener wrapper". Any later change to that surface, such as a new allow syntax or a new subdirective, has to be made in both places. If one copy is missed, TCP and UDP accept different configs for the same directive name.

`packetconnwrapper.go:77-91` repeats `listenerwrapper.go:89-103` line for line:

```go
func (pp *PacketConnWrapper) Provision(ctx caddy.Context) error {
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)   // ← same loop as ListenerWrapper.Provision
```

`module.go:97-114` repeats the `allow`/`deny`/`fallback_policy` cases of `ListenerWrapper.UnmarshalCaddyfile` (`module.go:62-74`):

```go
case "allow":
	w.Allow = append(w.Allow, d.RemainingArgs()...)
case "deny":
	w.Deny = append(w.Deny, d.RemainingArgs()...)
case "fallback_policy":                         // ← same parsing as the listener wrapper
```

> 🧭 **Alternative:** Extract an embedded `upstreamRules` struct that owns `Allow`, `Deny`, `FallbackPolicy` and the parsed prefixes. Give it a `provision()` method, a `decide(net.Addr)` method that wraps `upstreamPolicy`, and an `unmarshalSubdirective(d)` that handles the three shared keys. Embed it in both wrappers so the JSON field names stay the same. `ListenerWrapper` then only adds `timeout`, and each wrapper keeps its own docs for what the policies mean per stream or per datagram.

Out of lens (verify with /punchcard): `process` (`packetconnwrapper.go:149-150`) and `upstreamPolicy` (`listenerwrapper.go:120-127`) re-parse `upstream.String()` with `SplitHostPort` and `ParseAddr` on every datagram, although the upstream is already a `*net.UDPAddr`. Measure this before deciding whether it matters.