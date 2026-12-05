## 🟠 Reshape #1 before merge.

One change is needed before this goes to `/punchcard`: stop the eviction path from scanning the whole client table under the lock on every datagram once the table is full. The duplicated config code (#2) can be cleaned up in the same pass but doesn't block the merge.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | A full client table forces a 65,536-entry scan under the lock for every new datagram | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` |
| 2 | 🟡 DESIGN NOTE | The allow/deny/fallback config, Provision and Caddyfile parsing are copied into a second wrapper | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` |

---

### 🟠 1 · A full client table forces a 65,536-entry scan under the lock for every new datagram

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` · *Principle:* **Ship the bound with anything that grows with traffic** — Michael Nygard (*Release It!*), Heather Adkins et al. (*Building Secure and Reliable Systems*).

The PR adds the 65,536-entry cap to defend against forged source addresses. But the code that enforces the cap makes that same attack expensive for the server. Every call from `ReadFrom` goes through `remember`. Once the table is full, two conditions trigger a full prune: the table is full, or 5 minutes have passed since the last prune. While the table is full of fresh entries, each datagram from a new client address walks all 65,536 entries, deletes none, and is then turned away by the second check. That whole walk happens while holding `c.mu`, so every `WriteTo` reply for a real client waits on it too.

In `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:191-209`:

```go
func (c *packetConn) remember(client *net.UDPAddr, proxy net.Addr) {
	...
	c.mu.Lock()
	defer c.mu.Unlock()
	_, known := c.peers[key]
	if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL {   // ← "full" alone triggers the scan, with no rate limit
		for k, peer := range c.peers {                                                         // ← O(N) under the mutex WriteTo also takes
			if now.Sub(peer.lastSeen) > proxiedPeerTTL {
				delete(c.peers, k)
			}
		}
		c.lastPrune = now
	}
	if !known && len(c.peers) >= maxProxiedPeers {
		return
	}
```

The read loop that QUIC drives calls this for every datagram (`packetconnwrapper.go:130-141`), and `WriteTo` takes the same lock (`packetconnwrapper.go:214-216`). So one flood from an allowed proxy range slows down both directions for every client of the shared HTTP/3 listener.

> 🧭 **Alternative:** Base the scan only on time. Remove the `!known && len(c.peers) >= maxProxiedPeers ||` part so a full prune runs at most once per interval, and let the existing check at line 205 turn away new addresses until then. If you'd rather evict as you go, use an insertion-ordered structure (a `container/list` LRU next to the map) so eviction costs O(1). Either way, keep these working: replies go back to the proxy the client came through, entries expire after the 5-minute TTL, and the 65,536-address cap.

---

### 🟡 2 · The allow/deny/fallback config, Provision and Caddyfile parsing are copied into a second wrapper

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

The PR shares the policy decision (`upstreamPolicy`), but the rest of the same knowledge now exists twice. Both wrappers have the same three fields with the same JSON tags. Each has its own loop that parses the CIDR lists. And `module.go:89-117` repeats the `allow`/`deny`/`fallback_policy` cases from `module.go:62-74`. Any new upstream-trust option, or any change to validation or error wording, now has to be made in both places, or the TCP and UDP wrappers quietly behave differently.

In `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77-92` (also at `listenerwrapper.go:89-103`):

```go
func (pp *PacketConnWrapper) Provision(ctx caddy.Context) error {
	for _, cidr := range pp.Allow {               // ← same loop as ListenerWrapper.Provision
		ipnet, err := netip.ParsePrefix(cidr)
		...
		pp.allow = append(pp.allow, ipnet)
	}
	for _, cidr := range pp.Deny {
```

This is a note rather than a blocker because both copies sit in one package and are easy to merge later. It becomes more expensive once more options are added.

> 🧭 **Alternative:** Pull `Allow`/`Deny`/`FallbackPolicy` and the parsed `allow`/`deny` into one embedded struct. Give it three methods: one that provisions it, one that handles a shared Caddyfile token (`allow`/`deny`/`fallback_policy`), and `policy(upstream)` wrapping `upstreamPolicy`. Embed it in both wrappers; Go puts an embedded struct's fields at the top level of the JSON, so the generated JSON and the adapt test output stay the same. `ListenerWrapper` keeps only its `timeout` case.

---

Out of lens (verify with /punchcard): `packetConn` does not implement `Unwrap()`, so if a second packet conn wrapper is stacked on top of it, the `underlying[T]` search for socket buffer setters stops at this wrapper (`packetconnwrapper.go:246`).