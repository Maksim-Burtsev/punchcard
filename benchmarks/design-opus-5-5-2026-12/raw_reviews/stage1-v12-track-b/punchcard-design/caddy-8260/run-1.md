## 🟠 Reshape #1 before merge.

Fix #1 first: the client table's eviction sweep runs on the HTTP/3 datagram hot path, and an attacker can force it to run on every datagram. #2 and #3 don't block the merge but are cheap to fix in the same pass.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Full sweep of the client table, holding the lock, on every new-client datagram once the table is full | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` |
| 2 | 🟡 DESIGN NOTE | Allow/deny/fallback config is copied instead of shared between the two wrappers | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:78` |
| 3 | 🟡 DESIGN NOTE | The trust policy is frozen into a pooled listener that ignores wrapper changes on reload | `listeners.go:479` |

---

### 🟠 1 · Full sweep of the client table, holding the lock, on every new-client datagram once the table is full

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` · *Principle:* **Ship the bound with anything that grows with traffic** — Michael Nygard (*Release It!*), Heather Adkins et al. (*Building Secure and Reliable Systems*).

The 65536-entry cap is meant to protect against forged sources, but the way it is enforced is the costly part. While the table is full of entries less than 5 minutes old, every datagram from an address not in the table re-runs a full pass over up to 65536 entries inside `c.mu`. Nothing is evicted, so the next one does the same. `WriteTo` takes the same mutex on every reply (`packetconnwrapper.go:214`), so the scan sits on both the read and write paths of every HTTP/3 connection on that socket. The PR describes exactly this traffic shape: anyone who can send datagrams that appear to come from an allowed proxy can claim any client address.

`packetconnwrapper.go:191-208` at HEAD:

```go
func (c *packetConn) remember(client *net.UDPAddr, proxy net.Addr) {
	...
	c.mu.Lock()
	defer c.mu.Unlock()
	_, known := c.peers[key]
	if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL { // ← "full" alone triggers the sweep, with no rate limit
		for k, peer := range c.peers {                                                     // ← O(65536) under c.mu
			if now.Sub(peer.lastSeen) > proxiedPeerTTL {
				delete(c.peers, k)
			}
		}
		c.lastPrune = now
	}
	if !known && len(c.peers) >= maxProxiedPeers {
		return                                                                              // ← nothing was evicted, so the next new key scans again
	}
```

> 🧭 **Alternative:** Use the cap only to decide whether a new entry is admitted, and never let it trigger a sweep. Drop the `!known && len(c.peers) >= maxProxiedPeers ||` clause so the sweep runs at most once per `proxiedPeerTTL`, and keep the check at line 205 as a cheap refusal. If you want expiry to cost only as much as the number of expired entries, keep the peers in a list ordered by `lastSeen` (e.g. `container/list` plus the map) and pop expired entries from the front. Either way, the per-socket table, the TTL and the cap all stay.

---

### 🟡 2 · Allow/deny/fallback config is copied instead of shared between the two wrappers

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:78` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

The diff factors out only the decision (`upstreamPolicy`). The rest of the upstream-trust config is now duplicated in both wrappers:

- the `Allow`/`allow`, `Deny`/`deny` and `FallbackPolicy` fields
- the CIDR parsing loops in `Provision`
- the `allow`/`deny`/`fallback_policy` Caddyfile cases (`module.go:42` and `module.go:89`)

The next change to how a trusted range is written will be made in one wrapper and silently missed in the other. That could be accepting bare IPs, or reusing `caddyhttp.CIDRExpressionToPrefix` (`modules/caddyhttp/ip_range.go:106`). The parsing in `packetconnwrapper.go:77-91` repeats `listenerwrapper.go:89-102` line for line:

```go
func (pp *PacketConnWrapper) Provision(ctx caddy.Context) error {
	for _, cidr := range pp.Allow {          // ← same loop as listenerwrapper.go:90
		ipnet, err := netip.ParsePrefix(cidr)
		...
		pp.allow = append(pp.allow, ipnet)
	}
	for _, cidr := range pp.Deny {           // ← same loop as listenerwrapper.go:96
```

> 🧭 **Alternative:** Move `Allow`/`Deny`/`FallbackPolicy` and the parsed prefixes into one unexported struct embedded in both wrappers. Give it a `provision()` method, a `policy(net.Addr)` method that replaces the free `upstreamPolicy` function, and a single Caddyfile helper for the three shared options. `ListenerWrapper` keeps only `Timeout` and its closure for go-proxyproto. The JSON field names must not change.

---

### 🟡 3 · The trust policy is frozen into a pooled listener that ignores wrapper changes on reload

`listeners.go:479` · *Principle:* **Ship the bound with anything that grows with traffic** — Michael Nygard (*Release It!*), Heather Adkins et al. (*Building Secure and Reliable Systems*).

This is the first packet conn wrapper whose config is a security boundary. Its `allow` list lands where config changes are never seen: wrappers are applied only inside the `LoadOrNew` constructor for the shared QUIC listener (`listeners.go:458`). The wrapped conn holds the module instance from the first config (`packetconnwrapper.go:99`, `wrapper: pp`). So removing a compromised proxy from `allow` and reloading leaves that proxy able to set the client address for every HTTP/3 request until a full restart. The PR description reaches the same conclusion from reading the code. Admitting the caveat in the description does not remove it.

`listeners.go:476-480`:

```go
		} else {
			// wrap packet conn before QUIC
			for _, pcWrapper := range opts.PacketConnWrappers {
				h3ln = pcWrapper.WrapPacketConn(h3ln)   // ← runs only when the pooled listener is first created
			}
		}
```

> 🧭 **Alternative:** Don't let `ListenQUIC` reuse a pooled listener without noticing that its wrappers changed. Record the wrapper config (the raw JSON the server already holds in `PacketConnWrappersRaw`) on the pooled value. When a later call reuses the listener with a different set, fail or log loudly, rather than documenting "restart required" as website prose. If the fix stays out of this PR, link it as a follow-up before `allow` is documented as a security control.