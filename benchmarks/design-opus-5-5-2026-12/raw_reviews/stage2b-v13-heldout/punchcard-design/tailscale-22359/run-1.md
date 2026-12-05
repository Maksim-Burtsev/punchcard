## 🟠 Reshape #1–#2 before merge.

The direct address chosen for each send is now decided in two places. Move the dual-send rule into the existing send-address selector, and restore the `forceMirror` argument that the merge dropped, before running `/punchcard`.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Second trust window and send decision outside `addrForSendLocked` | `wgengine/magicsock/endpoint.go:1183` |
| 2 | 🟠 RESHAPE | Merge resolution silently reverts the DERP-mirror wiring | `wgengine/magicsock/endpoint.go:1182` |

---

### 🟠 1 · Second trust window and send decision outside `addrForSendLocked`

`wgengine/magicsock/endpoint.go:1183` · `send` now consults a second rule (`altAddr`/`altAddrUntil`) next to `addrForSendLocked`. Anyone who changes path-trust policy later has to keep two expiry clocks and two "did bestAddr answer?" checks in step.

*Principle:* **Give every fact one authoritative home** — Martin Fowler (*Refactoring*), Martin Kleppmann & Chris Riccomini (*Designing Data-Intensive Applications*).

<details>
<summary>Evidence</summary>

`addrForSendLocked` (`endpoint.go:697-713`) is where the code already decides "trusted bestAddr only, or bestAddr plus a second path." It returns `udpAddr` plus `derpAddr` when bestAddr isn't trusted. Its doc already carries `TODO(val): Rewrite the addrFor*Locked() variations to share code.`. The PR adds a parallel selector instead:

```go
udpAddr, derpAddr, startWGPing := de.addrForSendLocked(now)
altAddr := de.altAddrForSendLocked(now, udpAddr)        // ← second send decision
...
de.altAddr = alt
de.altAddrUntil = now.Add(trustUDPAddrDuration)         // ← second trust clock (endpoint.go:206-207)
...
if de.bestAddrAt.After(pingAt) {                        // ← liveness inferred from bestAddrAt (endpoint.go:194)
```

There are now two trust windows: `trustBestAddrUntil` and `altAddrUntil`. Three paths have to clear them in step: `setBestAddrLocked`, `clearBestAddrLocked`, and the pong branch at `endpoint.go:2120`. The new code also uses `bestAddrAt` to mean "bestAddr was last heard from." But `noteRecvActivity` (`endpoint.go:656-657`) refreshes `trustBestAddrUntil` without touching `bestAddrAt`, so that field is not the only record of bestAddr liveness. `endpointState[...].recentPongs` (`endpoint.go:537`) already stores the pong history for each address.

</details>

> 🧭 **Alternative:** Have `addrForSendLocked` return the extra direct address alongside `udpAddr`/`derpAddr`, using the same trust-window logic. Work out "bestAddr hasn't answered since pingAt" from the pong history `endpointState` already keeps, not from a separate `altAddrUntil` clock. WireGuard-only selection and DERP mirroring must keep working unchanged.

---

### 🟠 2 · Merge resolution silently reverts the DERP-mirror wiring

`wgengine/magicsock/endpoint.go:1182` · The merge commit `c76cc74` resolved the `send` call site using the feature branch's old one-argument call. That quietly removes `forceMirror` from this call, which an unrelated change (`ee54083`, "mirror retried hybrid handshakes over DERP") had added. The dual-send diff now also changes that other change's behavior.

*Principle:* **One hat per edit** — Martin Fowler (*Refactoring*), Michael Feathers (*Working Effectively with Legacy Code*).

<details>
<summary>Evidence</summary>

At HEAD, `send` still takes `forceMirror` and the selector still declares it, but this one call site no longer passes it. The other three callers (`endpoint.go:783`, `:993`, `:2348`) pass `false`:

```go
func (de *endpoint) addrForSendLocked(now mono.Time, forceMirror bool) (...) // endpoint.go:697
func (de *endpoint) send(flow int, buffs [][]byte, offset int, forceMirror bool) error // endpoint.go:1174
	udpAddr, derpAddr, startWGPing := de.addrForSendLocked(now)              // ← endpoint.go:1182, arg dropped
```

`ee54083` is in the base but is not an ancestor of the feature commit `12d60dd`. In `12d60dd`, `addrForSendLocked` still had the one-argument signature, so the conflict was resolved toward the old side.

</details>

> 🧭 **Alternative:** Rebase onto `main` and pass `forceMirror` through at `endpoint.go:1182`, so the only change to `send` in this diff is the extra send to the alternate address.