## 🟠 Reshape #1 before merge.

The module sits in the right place: the new wrapper uses the core `caddy.PacketConnWrapper` seam in `listeners.go:771`, and the PR moves the allow/deny decision into the shared `upstreamPolicy`. Two things need work. Before merge, change how the client-address table is pruned once it is full (#1). The config and Caddyfile parsing copied from the TCP listener wrapper is a lower-priority note (#2).

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | A full client table rescans all 65,536 entries for every new client datagram while holding the lock that `WriteTo` also needs | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` |
| 2 | 🟡 DESIGN NOTE | The allow/deny/fallback config, the CIDR parsing and the Caddyfile parsing are copied from `ListenerWrapper` | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` |

---

### 🟠 1 · A full client table rescans all 65,536 entries for every new client datagram while holding the lock that `WriteTo` also needs

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` · *Principle:* **Ship the bound with anything the change lets grow with traffic** — Michael Nygard (*Release It!*), Heather Adkins et al. (*Building Secure and Reliable Systems*).

The PR adds the 65,536-entry cap so that forged source addresses can't grow the table forever. But once the table is full, every datagram from an unknown client walks the whole map. It does this inside `ReadFrom` (`:130` → `:182`), holding `c.mu`, which `WriteTo` locks on every outgoing packet (`:214`). So the attack the cap is meant to handle is the case where the cap costs the most, on the path every HTTP/3 connection uses. The full-table check also does nothing useful: if the timed prune ran less than 5 minutes ago, a rescan can only find entries that expired since then.

In `packetconnwrapper.go:194-208`, the size check is joined with `||` to the time-based prune:

```go
	c.mu.Lock()
	defer c.mu.Unlock()
	_, known := c.peers[key]
	if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL { // ← full table ⇒ O(N) scan per unknown-client datagram
		for k, peer := range c.peers {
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

> 🧭 **Alternative:** Run the prune only on its timer: remove the `!known && len(c.peers) >= maxProxiedPeers ||` part of the condition and keep the refusal at `:205`. A full table then turns away new clients in O(1) until the next timed sweep. If oldest-first eviction is wanted, keep the entries in a list ordered by expiry (e.g., `container/list` next to the map) and drop the oldest in O(1) instead of scanning. Keep the TTL refresh on each datagram and the hard cap.

---

### 🟡 2 · The allow/deny/fallback config, the CIDR parsing and the Caddyfile parsing are copied from `ListenerWrapper`

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Dave Thomas & Andy Hunt (*The Pragmatic Programmer*).

The PR moves the policy *decision* into one shared function, `upstreamPolicy`. The rest of the trust configuration is still copied, and both copies will need the same edit whenever the policy syntax changes: the `Allow`/`Deny`/`FallbackPolicy` fields and their hidden `allow`/`deny` copies (`packetconnwrapper.go:41-65` vs `listenerwrapper.go:45-83`), the CIDR-parsing loops, and the `allow`/`deny`/`fallback_policy` Caddyfile cases. The field docs have already started to differ: the two copies describe IGNORE differently, and only the TCP copy has the note that `FallbackPolicy` expects a string, not a number. Both copies are config code that runs rarely, so this is a note, not a blocker.

`packetconnwrapper.go:77-92` repeats the loop at `listenerwrapper.go:89-103` line for line:

```go
func (pp *PacketConnWrapper) Provision(ctx caddy.Context) error {
	for _, cidr := range pp.Allow {          // ← same loop as ListenerWrapper.Provision
		ipnet, err := netip.ParsePrefix(cidr)
		...
	for _, cidr := range pp.Deny {
```

`module.go:99-112` repeats the parsing at `module.go:62-74`:

```go
		case "allow":                          // ← same three cases as ListenerWrapper.UnmarshalCaddyfile
			w.Allow = append(w.Allow, d.RemainingArgs()...)
		case "deny":
		...
		case "fallback_policy":
```

> 🧭 **Alternative:** Move `Allow`, `Deny`, `FallbackPolicy` and the parsed prefixes into an unexported struct that both wrappers embed. Give it a `provision()` method and an `unmarshalOption(d)` helper. Each wrapper keeps only what is its own (`timeout` and `policy` for TCP; `WrapPacketConn` for UDP). The JSON keys and Caddyfile syntax of both modules have to stay the same.