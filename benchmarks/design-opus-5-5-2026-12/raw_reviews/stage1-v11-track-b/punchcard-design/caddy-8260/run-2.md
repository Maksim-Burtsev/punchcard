## 🟠 Reshape #1 before merge.

Change the client table so that a new client arriving while the table is full does not trigger a scan of every entry under the shared lock. Fix that before merge. Folding the duplicated config into one shared type can come after.

The design fits Caddy in most respects:
- The wrapper sits at the `caddy.packetconns` seam that `ListenQUIC` exposes (`listeners.go:476-480`).
- The allow/deny/fallback decision is extracted into `upstreamPolicy`, which both wrappers now call.
- The table of remembered clients has both a time limit and a size limit.

The two problems below are in how that table is cleaned up and in the configuration code that was copied rather than shared.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Full client table is scanned on each new client, inside the lock every reply takes | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` |
| 2 | 🟡 DESIGN NOTE | Allow/deny/fallback config is copied instead of shared between the two wrappers | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:38` |

---

### 🟠 1 · Full client table is scanned on each new client, inside the lock every reply takes

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` · *Principle:* **Ship the bound with anything the change lets grow with traffic** — Michael Nygard (*Release It!*), Heather Adkins et al. (*Building Secure and Reliable Systems*).

The description says the 65536-entry limit exists to stop forged source addresses from growing the table. The way the limit is enforced turns that same flood into a scan of every entry. The table is full exactly when a flood of new addresses is arriving. In that state, every datagram from an unseen address walks the whole map while holding `c.mu`. That happens on the single `ReadFrom` path feeding the QUIC transport.

`WriteTo` takes the same mutex for every outgoing packet. As a result, replies to legitimate clients queue behind those scans.

In `packetconnwrapper.go:191-209`, the clean-up is triggered either by the 5-minute timer or by "full and the client is unknown":

```go
	_, known := c.peers[key]
	if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL {   // ← full + unknown ⇒ O(N) scan, every time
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

If all entries are younger than 5 minutes, the scan removes nothing. The next unknown address scans again, so during a sustained flood every new address pays the full scan. `WriteTo` (`packetconnwrapper.go:212-216`) locks the same `c.mu` on every reply.

> 🧭 **Alternative:** Make rejecting a client when the table is full cost O(1). The simplest fix is to drop the `!known && len(c.peers) >= maxProxiedPeers` condition from the prune trigger. Pruning then happens only on the `proxiedPeerTTL` timer, and a full table refuses a new address without scanning, as line 205 already does.
>
> If evicting the least-recently-seen client is the preferred behaviour, use an ordered structure instead. One option is a map plus `container/list` from the Go standard library, which allows O(1) removal of the oldest entry.
>
> What must keep working:
> - known clients are still refreshed on each datagram
> - replies still go back to the remembered proxy
> - the table never holds more than `maxProxiedPeers` entries

---

### 🟡 2 · Allow/deny/fallback config is copied instead of shared between the two wrappers

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:38` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

The description says `allow`, `deny` and `fallback_policy` "work as in the `proxy_protocol` listener wrapper". The diff shares only the decision function. Three other pieces now exist as parallel copies:
- **The config fields:** the `Allow`/`allow`/`Deny`/`deny`/`FallbackPolicy` fields are declared twice, at `packetconnwrapper.go:38-65` and `listenerwrapper.go:45-83`.
- **The address parsing:** the loops that parse the ranges with `netip.ParsePrefix` are duplicated at `packetconnwrapper.go:77-91` and `listenerwrapper.go:90-103`.
- **The Caddyfile parsing:** the parsers are duplicated at `module.go:89-117` and `module.go:42-79`.

A later change to this shared filter would have to be made in both copies, and nothing points from one to the other. Examples would be a shorthand for private address ranges, or stricter validation of `fallback_policy`. If that change lands in only one copy, the two directives drift apart.

The packet wrapper's `Provision` (`packetconnwrapper.go:77-91`) repeats the listener wrapper's loop line for line:

```go
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)   // ← same loop as listenerwrapper.go:90-96
		if err != nil {
			return err
		}
		pp.allow = append(pp.allow, ipnet)
	}
```

> 🧭 **Alternative:** Move the five fields into one unexported struct embedded in both wrappers. That struct would also own:
> - a `provision()` method that parses the ranges
> - a helper that handles the `allow`/`deny`/`fallback_policy` Caddyfile options
> - the `upstreamPolicy` decision
>
> Go's JSON encoding treats fields of an embedded struct as if they were declared directly, so the JSON keys `allow`, `deny` and `fallback_policy` stay the same. Each wrapper keeps only what differs: `timeout` on the listener wrapper, and the per-datagram meaning of each policy in the packet wrapper's documentation.

---

I followed the skill read-only: no builds, tests, file edits or subagents, and nothing beyond reading the change, the surrounding Caddy files and two of the skill's principle chapters (the ones on failure and on module design). I also left out other candidates that did not pass the skill's checks:
- **The `underlying[T]` helper:** it re-implements the Unwrap loop in `listeners.go:467-475`, but it is small, local and cheap to change.
- **The extraction of `upstreamPolicy`:** it is in the same commit as the new feature, but it is a small, behaviour-preserving preparation step that the new code needs.