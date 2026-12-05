## 🟠 Reshape #1 before merge.

Before merging, change `remember` so that a full peer table no longer triggers a scan of the whole map under the lock on every datagram. Also fold the copied allow/deny/fallback config handling into one shared home.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Full peer table scans all 65,536 entries under the mutex on each new client | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` |
| 2 | 🟡 DESIGN NOTE | Allow/deny/fallback config handling is copied rather than shared | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` |

---

### 🟠 1 · Full peer table scans all 65,536 entries under the mutex on each new client

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` · *Principle:* **Ship the bound with anything that grows with traffic** — Michael Nygard (*Release It!*), Heather Adkins et al. (*Building Secure and Reliable Systems*).

The description says the 65,536 cap stops forged source addresses from growing the table. That same forged traffic is what fills it. Once it is full and every entry is younger than 5 minutes, each datagram from an unknown client address makes `remember` walk all 65,536 entries while holding `c.mu`. Nothing is evicted, so the next unknown address pays for the full walk again. `WriteTo` takes the same mutex for every outgoing QUIC packet, so replies to real clients wait behind those scans. The cap limits memory but makes the work per datagram O(N) at exactly the moment an attacker is aiming at it.

`packetconnwrapper.go:194-209`:

```go
	c.mu.Lock()
	defer c.mu.Unlock()
	_, known := c.peers[key]
	if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL {  // ← capacity alone triggers a full scan
		for k, peer := range c.peers {                                                         // ← O(65536) under c.mu
			if now.Sub(peer.lastSeen) > proxiedPeerTTL {
				delete(c.peers, k)
			}
		}
		c.lastPrune = now
	}
	if !known && len(c.peers) >= maxProxiedPeers {
		return                                                                                 // ← nothing evicted; next unknown key scans again
	}
```

`WriteTo` takes the same lock on every send (`packetconnwrapper.go:212-217`):

```go
	if udpAddr, ok := addr.(*net.UDPAddr); ok {
		c.mu.Lock()                                  // ← contends with the scan above
		peer, ok := c.peers[peerKey(udpAddr)]
```

> 🧭 **Alternative:** Remove the `!known && len(c.peers) >= maxProxiedPeers ||` clause from the condition that triggers the scan. Pruning then runs only on the `lastPrune` TTL schedule, at most once per `proxiedPeerTTL`, and a full table simply refuses new keys without scanning. If you want a full table to evict the oldest entry instead, keep the entries in an order sorted by last-seen time (for example, `container/list` next to the map), so removing the oldest entry is a constant-time step at the front. Either way, keep the 65,536 cap and the 5-minute TTL as they are.

---

### 🟡 2 · Allow/deny/fallback config handling is copied rather than shared

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Steve McConnell (*Code Complete*).

The PR extracts the policy decision into `upstreamPolicy` so both wrappers share it. But it copies the code that sets up that decision's inputs:
- the `Allow`/`Deny`/`FallbackPolicy` fields
- the CIDR-parsing loops in `Provision`
- the `allow`/`deny`/`fallback_policy` Caddyfile cases

If either wrapper's version is changed later (for example, to accept bare IPs as well as CIDR ranges, or to add an option) without the other, `proxy_protocol` behaves differently over TCP and UDP without any error. This is cold, package-local code, so it is a note rather than a blocker.

`packetconnwrapper.go:77-91` duplicates `listenerwrapper.go:89-103` line for line:

```go
func (pp *PacketConnWrapper) Provision(ctx caddy.Context) error {
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)   // ← same loop as ListenerWrapper.Provision
		...
		pp.allow = append(pp.allow, ipnet)
	}
	for _, cidr := range pp.Deny {
```

`module.go:42-80` (`ListenerWrapper.UnmarshalCaddyfile`) and the new `PacketConnWrapper.UnmarshalCaddyfile` in `module.go` have the same `allow`/`deny`/`fallback_policy` cases. The only difference is that the listener version also accepts `timeout`.

> 🧭 **Alternative:** Move the three exported fields and their parsed `allow`/`deny` slices into one unexported struct that both wrappers embed. Give it a single `provision()` method and a single Caddyfile helper for the shared subdirectives, which reports whether it handled the token. `ListenerWrapper` keeps its own `timeout` case. Both wrappers keep calling `upstreamPolicy` on the shared prefixes, and the JSON field names `allow`/`deny`/`fallback_policy` must stay the same.