## 🟠 Reshape #1 before merge.

Before merging, change how the client table enforces its size limit so that a full table does not trigger a scan of every entry under the mutex on each datagram. The duplicated config code (#2) is a non-blocking note.

The design is sound overall. The wrapper uses the `caddy.packetconns` seam from #7180, and the allow/deny decision has been moved into one shared function, `upstreamPolicy`. One structural problem remains: the code that keeps the client table bounded runs on the read path for every datagram.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Peer-table cap enforced by a full-table scan under the mutex on every new client once full | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` |
| 2 | 🟡 DESIGN NOTE | Allow/deny/fallback config, CIDR parsing and Caddyfile parsing copied from the listener wrapper | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` |

---

### 🟠 1 · Peer-table cap enforced by a full-table scan under the mutex on every new client once full

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` · *Principle:* **Ship the bound with anything that grows with traffic** — Michael Nygard (*Release It!*), Heather Adkins et al. (*Building Secure and Reliable Systems*).

The cap is the right idea, but the code enforces it in a costly way. Once the table holds 65,536 entries that are all younger than 5 minutes, every datagram from a new client address scans the whole map under `c.mu`. The scan deletes nothing, and the next new address scans again.

The description names this exact case as the threat the cap defends against: forged source addresses. A busy proxy with more than 65k active client ports in a 5-minute window hits it too. `ReadFrom` calls `remember` for every USE datagram, and `WriteTo` takes the same lock, so QUIC's read and write paths both wait on the scan.

At `packetconnwrapper.go:191-209`, the condition reads `(!known && full) || ttlElapsed`, so "table full" alone is enough to trigger a scan:

```go
func (c *packetConn) remember(client *net.UDPAddr, proxy net.Addr) {
	key := peerKey(client)
	now := time.Now()
	c.mu.Lock()
	defer c.mu.Unlock()
	_, known := c.peers[key]
	if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL { // ← full table ⇒ O(65536) scan per new client
		for k, peer := range c.peers {
			if now.Sub(peer.lastSeen) > proxiedPeerTTL {
				delete(c.peers, k)
			}
		}
		c.lastPrune = now
	}
	if !known && len(c.peers) >= maxProxiedPeers { // ← cap check already rejects the insert on its own
		return
	}
```

The ReadFrom path at `packetconnwrapper.go:130-182` reaches this function for every datagram that resolves to a header client address.

> 🧭 **Alternative:** Run the sweep only when the TTL interval has elapsed. Remove the `!known && len(c.peers) >= maxProxiedPeers ||` clause from line 197, so a full table goes straight to the cap check at line 205 and turns new clients away in O(1). This keeps the current guarantees: the table never exceeds `maxProxiedPeers`, idle entries still expire, and `WriteTo` keeps routing known clients to their proxy. If eviction under a full table is required, use a structure that bounds the work per insert, such as an LRU list or expiry buckets, instead of scanning everything.

---

### 🟡 2 · Allow/deny/fallback config, CIDR parsing and Caddyfile parsing copied from the listener wrapper

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` · *Principle:* **Treat duplicated knowledge as a defect on sight** — Dave Thomas & Andy Hunt (*The Pragmatic Programmer*), John Ousterhout (*A Philosophy of Software Design*).

The PR moved the allow/deny decision into `upstreamPolicy`, but the configuration around it now exists in two copies:
- the `Allow`/`allow`, `Deny`/`deny` and `FallbackPolicy` fields (`packetconnwrapper.go:41-65` vs `listenerwrapper.go:45-83`)
- the CIDR-parsing loops in `Provision` (`packetconnwrapper.go:77-91` vs `listenerwrapper.go:89-103`)
- the `allow`/`deny`/`fallback_policy` Caddyfile cases (`module.go:97-114` vs `module.go:62-77`)

Any new upstream option, such as a new address form or a trusted-network rule, must now be added in both places. If one copy is missed, the TCP and UDP `proxy_protocol` modules quietly start accepting different configs. The code is cold and package-local, so this is a note, not a blocker.

`packetconnwrapper.go:77-90` repeats `listenerwrapper.go:89-102` line for line:

```go
func (pp *PacketConnWrapper) Provision(ctx caddy.Context) error {
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)   // ← same loop as ListenerWrapper.Provision
		if err != nil {
			return err
		}
		pp.allow = append(pp.allow, ipnet)
	}
	for _, cidr := range pp.Deny {
		ipnet, err := netip.ParsePrefix(cidr)
```

> 🧭 **Alternative:** Pull the shared configuration into one struct that both wrappers embed, for example `upstreamPolicyConfig{Allow, Deny, FallbackPolicy, allow, deny}`. Give it three things:
> - a `provision()` method that parses the CIDRs;
> - a `policy(net.Addr)` method that wraps `upstreamPolicy`;
> - a Caddyfile helper that handles the `allow`/`deny`/`fallback_policy` tokens.
>
> `ListenerWrapper` keeps only its own `timeout` field and Caddyfile case. The JSON field names stay the same because embedded struct fields are inlined, so existing configs keep working.