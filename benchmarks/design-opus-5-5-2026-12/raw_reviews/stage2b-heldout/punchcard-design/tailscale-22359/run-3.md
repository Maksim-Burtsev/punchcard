## 🟠 Reshape #1–#2 before merge.

Move the dual-send decision into the existing send-address selector, and restore the base's `forceMirror` wiring at the `send` call site. Then run `/punchcard`.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | `altAddr` is a second path-selection state with its own send door outside `addrForSendLocked` | `wgengine/magicsock/endpoint.go:1183` |
| 2 | 🟠 RESHAPE | The merge drops the base's `forceMirror` argument from the `send` call site | `wgengine/magicsock/endpoint.go:1182` |

---

### 🟠 1 · `altAddr` is a second path-selection state with its own send door outside `addrForSendLocked`

`wgengine/magicsock/endpoint.go:1183` · *Principle:* **Give every fact one authoritative home** — Steve McConnell (*Code Complete*), Martin Kleppmann & Chris Riccomini (*Designing Data-Intensive Applications*).

Today, "where do this peer's packets go" is answered in one place: `addrForSendLocked`, using `bestAddr` and `trustBestAddrUntil`. This diff adds a second answer: `altAddr` plus `altAddrUntil`, with its own expiry, its own `isWireguardOnly` check and its own send block. Only `send()` consults it. The other readers of `addrForSendLocked` still see only the old answer: heartbeat pings at `:993`, `addrForPingSizeLocked` at `:783`, and `populatePeerStatus` at `:2348`, which sets `CurAddr`. In `send()`, the primary path gets per-family outbound metrics (`:1234`) and the `connCounter` update (`:1249`). The new path is a bare call with neither, so traffic accounting now depends on which door a packet went through.

`wgengine/magicsock/endpoint.go:1182-1183` computes the answer twice:

```go
udpAddr, derpAddr, startWGPing := de.addrForSendLocked(now)
altAddr := de.altAddrForSendLocked(now, udpAddr)   // ← second selector, invisible to heartbeat/status/ping-size callers
```

`wgengine/magicsock/endpoint.go:1252-1257` adds the second send door:

```go
if hasUDPTransport && altAddr.ap.IsValid() {
    ...
    de.c.sendUDPBatch(flow, altAddr, buffs, offset)   // ← no metrics, no connCounter, unlike udpAddr at :1222-1250
}
```

`addrForSendLocked` already handles "also send to a second path": it returns `derpAddr` beside `udpAddr` when mirroring (`wgengine/magicsock/endpoint.go:697-715`). Its doc comment also carries `TODO(val): Rewrite the addrFor*Locked() variations to share code`, and this change adds one more variant instead.

> 🧭 **Alternative:** Make `addrForSendLocked` the only place that decides where packets go, and have it return the alternate direct address as one more value next to `derpAddr`. `send`, heartbeat, `addrForPingSizeLocked` and `populatePeerStatus` then all read one answer. Move the per-path metrics and `connCounter` block into a small helper and call it for every UDP destination, so neither path skips accounting.
>
> A smaller option fixes the trust policy itself, where the problem starts. When `noteAltAddrLocked`'s condition holds, end `bestAddr`'s trust early (set `trustBestAddrUntil = now`). The existing `bestUntrusted` branch in `handlePongConnLocked` then promotes the answering address, the existing DERP mirroring covers the gap, and no second state is needed.

---

### 🟠 2 · The merge drops the base's `forceMirror` argument from the `send` call site

`wgengine/magicsock/endpoint.go:1182` · *Principle:* **Keep one hat per edit** — Martin Fowler (*Refactoring*), Michael Feathers (*Working Effectively with Legacy Code*).

This change is described as a dual-send feature, but its diff also undoes code from base commit `ee54083` ("mirror retried hybrid handshakes over DERP"). That commit's call is `de.addrForSendLocked(now, forceMirror)`, and this diff replaces it with `de.addrForSendLocked(now)`. The mirroring mechanism is still there on both sides of that call. `Conn.Send` still computes `forceMirror` (`wgengine/magicsock/magicsock.go:1545-1560`), `send` still takes it as a parameter (`:1174`), and `addrForSendLocked` still declares it (`:697`). Only the link between them is gone. A reviewer reading "dual-send to alternate address" would not look for an edit to the hybrid-handshake path, and nothing in the description or commits mentions it. In HEAD, the call at `:1182` passes one argument to a function that declares two.

`wgengine/magicsock/endpoint.go:1182` at HEAD, against the declaration at `:697`:

```go
udpAddr, derpAddr, startWGPing := de.addrForSendLocked(now)                       // ← base had (now, forceMirror)
func (de *endpoint) addrForSendLocked(now mono.Time, forceMirror bool) (...)       // ← :697, unchanged
```

> 🧭 **Alternative:** Redo the merge so `send` passes `forceMirror` through as the base does. The diff against the base should then touch only the `altAddr` mechanism, plus the selector changes from card 1. The hybrid-handshake mirroring to DERP must keep working whether or not an alternate address is active.