## 🟠 Reshape #1 before merge.

Before merge, replace the full-table prune in `remember` with expiry that takes constant time per datagram. Card #2 is a non-blocking cleanup that can go in the same pass.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Peer table pruning scans the whole map under the lock on the datagram hot path | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` |
| 2 | 🟡 DESIGN NOTE | Allow/deny/fallback config handling is copied between the two wrappers; only the decision was shared | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` |

---

### 🟠 1 · Peer table pruning scans the whole map under the lock on the datagram hot path

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` · *Principle:* **Ship the bound with anything that grows with traffic** — Michael Nygard (*Release It!*), Heather Adkins et al. (*Building Secure and Reliable Systems*).

Every QUIC connection on the shared HTTP/3 listener pays for this. Once the table holds 65,536 entries that are still fresh, every datagram from an unknown client address walks all 65,536 entries. It does this while holding `c.mu`, and `WriteTo` must take the same mutex for every outgoing packet. A busy proxy reaches that state through normal traffic. Anyone who can send from an allowed proxy address can force it on purpose, a risk the description itself names. While the table is full, a new client is not remembered, so `WriteTo` sends that client's replies straight to the client and skips the proxy. The 5-minute TTL and the 65,536 cap are real limits, but the way they are enforced costs O(N) per datagram.

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:196-208`:

```go
_, known := c.peers[key]
if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL { // ← fires on every unknown peer once full
	for k, peer := range c.peers {                                                        // ← O(N) scan…
		if now.Sub(peer.lastSeen) > proxiedPeerTTL {
			delete(c.peers, k)
		}
	}
	c.lastPrune = now
}
if !known && len(c.peers) >= maxProxiedPeers {
	return                                                                                 // ← new client silently not routed back via proxy
}
```

`WriteTo` waits on the same lock (`packetconnwrapper.go:214-216`):

```go
c.mu.Lock()
peer, ok := c.peers[peerKey(udpAddr)]  // ← every outbound QUIC packet waits behind the scan
c.mu.Unlock()
```

> 🧭 **Alternative:** Replace the scan-on-insert with expiry that costs O(1) per datagram. The simplest option is two generations of maps. Look up the key in `current`, then in `previous`. Every `proxiedPeerTTL`, set `previous = current` and start a fresh `current`, which drops the old `previous` wholesale. An LRU (`container/list` plus the map) also works: it evicts the oldest entry instead of refusing new ones, so new clients keep routing through the proxy under pressure. Either way, keep the cap, the TTL, the unmapped `netip.AddrPort` key, and the guarantee that a remembered client's replies go to its proxy.

---

### 🟡 2 · Allow/deny/fallback config handling is copied between the two wrappers; only the decision was shared

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

The description promises that `allow`, `deny` and `fallback_policy` "work as in the `proxy_protocol` listener wrapper". The diff shares only `upstreamPolicy`. The fields, the CIDR parsing and the Caddyfile options are copied. The next person to change upstream trust, for example by accepting bare IPs, adding a header validator, or changing how errors are reported, has to find both copies. If they miss one, TCP and UDP quietly disagree about which proxies are trusted.

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77-91`:

```go
func (pp *PacketConnWrapper) Provision(ctx caddy.Context) error {
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)  // ← same loop as listenerwrapper.go:90-102
		...
		pp.allow = append(pp.allow, ipnet)
	}
	for _, cidr := range pp.Deny {
```

The same arms appear in `module.go:99-111`, `case "allow"`, `case "deny"` and `case "fallback_policy"`, and they match `module.go:62-74` line for line.

> 🧭 **Alternative:** Put the shared knowledge in `policy.go`. Add a small unexported `upstreamTrust` struct holding `Allow`/`Deny`/`FallbackPolicy` (JSON-flattened through embedding), a `provision()` that parses the prefixes, a `policy(net.Addr)` method that replaces the free `upstreamPolicy(addr, allow, deny, fallback)`, and an `unmarshalOption(d)` that each wrapper's `UnmarshalCaddyfile` calls before its own options (`timeout` stays only on the listener wrapper). The JSON shape and Caddyfile syntax stay exactly as they are, so the adapt test does not change.