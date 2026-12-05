## 🟠 Reshape #1 before merge.

Change how the client-address table enforces its limit so the full-table scan stays off the per-datagram read path; then merge. The two notes can be done as follow-ups.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | The client-address limit is enforced by a full-table scan under the connection lock on every read | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` |
| 2 | 🟡 DESIGN NOTE | Allow/deny/fallback config, CIDR parsing and Caddyfile parsing are copied from the listener wrapper | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` |
| 3 | 🟡 DESIGN NOTE | Socket-buffer forwarding is re-implemented in one plugin instead of following the core's Unwrap convention | `modules/caddyhttp/proxyprotocol/packetconnwrapper.go:241` |

---

### 🟠 1 · The client-address limit is enforced by a full-table scan under the connection lock on every read

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:197` · *Principle:* **Ship the bound with anything the change lets grow with traffic** — Michael Nygard (*Release It!*), Heather Adkins et al. (*Building Secure and Reliable Systems*).

The description says the 65536-entry limit is there so that forged source addresses can't grow the table without bound. But once the table is full, each datagram carrying a header for a new client address scans the whole map. That scan runs inside `ReadFrom`, which serves every HTTP/3 client on the listener, and it holds `c.mu`. `WriteTo` needs the same lock for every reply. So the limit stops memory growth, but it does so by putting an O(N) scan under the lock on the hot path, exactly when someone is forging addresses.

In `packetconnwrapper.go:194-208`:

```go
	c.mu.Lock()
	defer c.mu.Unlock()
	_, known := c.peers[key]
	if !known && len(c.peers) >= maxProxiedPeers || now.Sub(c.lastPrune) >= proxiedPeerTTL { // ← full-table trigger on every new key once full
		for k, peer := range c.peers {   // ← O(65536) walk while holding the lock WriteTo needs
			if now.Sub(peer.lastSeen) > proxiedPeerTTL {
				delete(c.peers, k)
			}
		}
		c.lastPrune = now
	}
```

`WriteTo` takes the same lock for every outgoing packet (`packetconnwrapper.go:212-216`):

```go
		c.mu.Lock()
		peer, ok := c.peers[peerKey(udpAddr)]
		c.mu.Unlock()
```

> 🧭 **Alternative:** Separate the limit check from the expiry sweep. Remove `!known && len(c.peers) >= maxProxiedPeers ||` from the prune trigger, so the sweep runs at most once per `proxiedPeerTTL`. When the table is full, do an O(1) check and drop the new entry, as line 205 already does. If you want new clients to evict old ones, keep the entries in a `container/list` ordered by `lastSeen` next to the map. Then eviction pops expired entries from the front in time proportional to the number removed. Either way, the existing behaviour has to keep working: a known client refreshes its entry, and `WriteTo` routes replies to the proxy that client came through.

---

### 🟡 2 · Allow/deny/fallback config, CIDR parsing and Caddyfile parsing are copied from the listener wrapper

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:77` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

The description promises that `allow`, `deny` and `fallback_policy` "work as in the `proxy_protocol` listener wrapper". Only the decision function (`upstreamPolicy`) was extracted, though. Three other pieces now exist in two copies:

- the exported config fields with their unexported `[]netip.Prefix` twins
- the CIDR-parsing loops in `Provision`
- the Caddyfile `allow`/`deny`/`fallback_policy` cases

If one wrapper later gains an option, such as accepting bare IPs or a range shorthand, the other quietly falls out of step, and users will reasonably expect both to behave the same.

The new `Provision` at `packetconnwrapper.go:77-91` is identical, line for line, to `ListenerWrapper.Provision` at `listenerwrapper.go:89-103`:

```go
func (pp *PacketConnWrapper) Provision(ctx caddy.Context) error {
	for _, cidr := range pp.Allow {
		ipnet, err := netip.ParsePrefix(cidr)   // ← same loop as listenerwrapper.go:90-96
```

The Caddyfile cases at `module.go:99-112` likewise repeat `module.go:62-74`.

> 🧭 **Alternative:** Put the shared policy into one unexported type that both wrappers use, next to `upstreamPolicy`. It would own `parsePrefixes(cidrs []string) ([]netip.Prefix, error)` and a `unmarshalPolicyOption(d, &allow, &deny, &fallback) (handled bool, err error)` that both `UnmarshalCaddyfile` methods call before their own `default:` case. Keep the JSON field names and the separate per-wrapper docs exactly as they are.

---

### 🟡 3 · Socket-buffer forwarding is re-implemented in one plugin instead of following the core's Unwrap convention

`modules/caddyhttp/proxyprotocol/packetconnwrapper.go:241` · *Principle:* **Conform to how this codebase already solves this class of problem** — John Ousterhout (*A Philosophy of Software Design*), George Fairbanks (*Just Enough Software Architecture*).

The core already has a way to reach the real socket so quic-go can tune it: it walks the `Unwrap() net.PacketConn` chain. It only does this when no wrappers are configured (`listeners.go:467-475`). This plugin adds its own generic `underlying[T]` walker and forwards `SetReadBuffer`/`SetWriteBuffer` through it. However, its own `packetConn` has no `Unwrap`. The result:

- every future packet conn wrapper has to copy this forwarding
- any wrapper stacked on top of this one can't reach the socket through it

The core loop at `listeners.go:467-472`:

```go
		if len(opts.PacketConnWrappers) == 0 {
			for {
				// retrieve the underlying socket, so quic-go can optimize.
				if unwrapper, ok := h3ln.(interface{ Unwrap() net.PacketConn }); ok {
```

The plugin's copy at `packetconnwrapper.go:241-251`:

```go
func underlying[T any](pc net.PacketConn) (T, bool) {
	for {
		if conn, ok := pc.(T); ok {
			return conn, true
		}
		unwrapper, ok := pc.(interface{ Unwrap() net.PacketConn })   // ← same chain walk as the core
```

> 🧭 **Alternative:** At minimum, give `packetConn` an `Unwrap() net.PacketConn` that returns `c.PacketConn`, so it takes part in the core's convention. Better, move the "forward socket-buffer sizing through the Unwrap chain" helper into the `caddy` package next to `PacketConnWrapper` (`listeners.go:771`). That way the plugin stops owning a mechanism that belongs to the packet-conn wrapper contract, and other wrappers can reuse it.