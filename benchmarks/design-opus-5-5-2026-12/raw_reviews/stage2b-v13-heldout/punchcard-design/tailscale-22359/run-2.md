## 🟠 Reshape #1–#2 before merge.

Before more data-path code goes in, move the "best address went silent" decision into the trust state magicsock already has, instead of adding a second address with its own timer.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | A second trusted-path state runs beside bestAddr's existing trust state | `wgengine/magicsock/endpoint.go:102` |
| 2 | 🟡 DESIGN NOTE | The extra send skips the per-path accounting tied to the primary UDP send | `wgengine/magicsock/endpoint.go:1256` |

---

### 🟠 1 · A second trusted-path state runs beside bestAddr's existing trust state

`wgengine/magicsock/endpoint.go:102` · Every future change to path trust, re-probing or relay discovery now has to account for two address/expiry pairs with their own clear rules. On the core send path, the endpoint can keep sending double UDP traffic for up to 6.5 s, and the PR includes no measurement showing the stall is fixed or what the extra traffic costs.

*Principle:* **Conform to how this codebase already solves this class of problem** — John Ousterhout (*A Philosophy of Software Design*), George Fairbanks (*Just Enough Software Architecture*).

<details>
<summary>Evidence</summary>

The diff adds a parallel address and expiry at `endpoint.go:102-103`. Its lifetime reuses bestAddr's trust constant (`endpoint.go:207`), and it has to be cleared in three places: `setBestAddrLocked` (`:166`), `clearBestAddrLocked` (`:1947`) and `handlePongConnLocked` (`:2120`):

```go
altAddr      epAddr
altAddrUntil mono.Time
...
de.altAddrUntil = now.Add(trustUDPAddrDuration) // ← second copy of bestAddr's trust window
```

The endpoint already has a mechanism for "we doubt bestAddr but must keep data flowing" at `endpoint.go:1781-1788`:

```go
// changedActiveDiscoLocked invalidates the current disco path for a re-probe,
// but keeps the bestAddr so data keeps flowing until a new path is confirmed.
func (de *endpoint) changedActiveDiscoLocked() {
	de.trustBestAddrUntil = 0      // ← the existing "doubt" lever
```

When bestAddr is untrusted, `send` (`:1191`) re-probes all paths, `addrForSendLocked` (`:700`) mirrors to DERP, and the next pong promotes a new best address (`:2099`, `|| bestUntrusted`). The new altAddr is not visible to `wantFullPingLocked`, `wantUDPRelayPathDiscoveryLocked` (`:1042`), `discoPing`, or the debug page (`debughttp.go:149`). Each of those still decides based on a bestAddr the PR itself treats as possibly dead.

</details>

> 🧭 **Alternative:** Delete `altAddr`/`altAddrUntil` and the helpers that manage them. In `handlePongConnLocked`, when a different direct address answers and `bestAddrAt` is not after `sp.at`, treat bestAddr as untrusted: either promote `thisPong` through the existing `setBestAddrLocked` branch, or zero `trustBestAddrUntil` as `changedActiveDiscoLocked` does. All the other trust readers then follow automatically. Back the 6.5 s stall claim with a reproduction before choosing between the two.

---

### 🟡 2 · The extra send skips the per-path accounting tied to the primary UDP send

`wgengine/magicsock/endpoint.go:1256` · The packets really go out on the wire, but the outbound IPv4/IPv6 metrics and the `connCounter` flow stats only count the primary send. The two drift apart whenever a dual-send window is open, and every later send-path change has to remember there are two send calls.

*Principle:* **Treat duplicated knowledge as a defect on sight** — Martin Fowler (*Refactoring*), Steve McConnell (*Code Complete*).

<details>
<summary>Evidence</summary>

At `endpoint.go:1214-1250`, the primary send is followed inline by metric selection (by address family and VNI) and the `connCounter` update. The new call at `:1252-1257` does neither:

```go
if hasUDPTransport && altAddr.ap.IsValid() {
	// Best-effort duplicate send; WireGuard drops the duplicate packets.
	de.c.sendUDPBatch(flow, altAddr, buffs, offset) // ← no metrics, no connCounter
}
```

The rules for accounting a UDP send now sit next to only one of the two send calls.

</details>

> 🧭 **Alternative:** If the duplicate send survives card 1, pull "send a batch to an epAddr and account for it" into one helper and call it for both addresses. Leave out only the bad-endpoint handling for the alternate address.