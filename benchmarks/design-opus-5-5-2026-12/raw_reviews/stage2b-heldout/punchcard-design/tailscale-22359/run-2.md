## 🟠 Reshape #1–#2 before merge.

Before merge, drop the separate alternate-address state machine. Settle the ambiguity in the existing trust and promotion logic, so each send goes through one door that handles its accounting.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | A second selected-path state with its own timer works around the trust rule instead of fixing it | `wgengine/magicsock/endpoint.go:2097` |
| 2 | 🟡 DESIGN NOTE | The duplicate send skips the per-path accounting that the primary send does inline | `wgengine/magicsock/endpoint.go:1256` |

---

### 🟠 1 · A second selected-path state with its own timer works around the trust rule instead of fixing it

`wgengine/magicsock/endpoint.go:2097` · *Principle:* **Fix the fault, not the symptom; give every fact one authoritative home** — Steve McConnell (*Code Complete*), Mark Seemann (*Code That Fits in Your Head*).

The stall comes from the promotion rule. While `trustBestAddrUntil` is still running, a pong from another address is ignored unless `betterAddr` says it is better. That holds even when this ping round shows the current best address has gone silent. The PR leaves that rule alone and adds a second path selection next to it: `altAddr` and `altAddrUntil`, with their own 6.5 s timer, set from `endpoint.go:2097`:

```go
bestUntrusted := now.After(de.trustBestAddrUntil)
if !bestUntrusted && !betterAddr(thisPong, de.bestAddr) && thisPong.epAddr != de.bestAddr.epAddr {
	de.noteAltAddrLocked(thisPong.epAddr, sp.at, now)   // ← parks the evidence in a side field
}
if betterAddr(thisPong, de.bestAddr) || bestUntrusted {   // ← the actual decision rule, unchanged
```

`noteAltAddrLocked` only pushes the alternate's expiry forward (`endpoint.go:207`: `de.altAddrUntil = now.Add(trustUDPAddrDuration)`). Its own doc comment says "the first reply decides which one becomes bestAddr", but replies from the alternate never promote it. Promotion still waits for the old trust window to run out, so the new state just covers that gap.

Every place that changes `bestAddr` or the candidate set now has to clear the alternate by hand. Today that happens at `endpoint.go:167` (`setBestAddrLocked`), `:1947` (`clearBestAddrLocked`, which repeats what `setBestAddrLocked` already did) and `:2120`. `deleteEndpointLocked` (`endpoint.go:609–625`) removes an address from `endpointState` and resets `bestAddr`, but it does not touch `altAddr`. That gap shows how this hand-kept copy drifts away from the per-address pong history `endpointState` already holds (`recentPongs`, `pongAt`).

> 🧭 **Alternative:** Put the fix in the promotion and trust rule. At line 2097, when a different direct address answers a ping sent after `bestAddrAt`, either promote it right away with `setBestAddrLocked`, or end the current trust with `trustBestAddrUntil = now`. The second option sends traffic through the existing "untrusted, so mirror" path (`addrForSendLocked` returns `udpAddr, de.derpAddr` at `endpoint.go:713`), and the next pong wins through `bestUntrusted`. Either way, delete `altAddr`, `altAddrUntil`, `noteAltAddrLocked`, `altAddrForSendLocked` and `clearAltAddrLocked`. Behaviour that must keep working: when the old best address answers again it stays best (`endpoint.go:2109–2120`), and relay and WireGuard-only paths keep their own selection.

---

### 🟡 2 · The duplicate send skips the per-path accounting that the primary send does inline

`wgengine/magicsock/endpoint.go:1256` · *Principle:* **Give every fact one authoritative home** — Martin Fowler (*Refactoring*), Brian Kernighan & Rob Pike (*The Practice of Programming*).

In `send()`, the work done for each UDP destination is written inline for `udpAddr`: `noteBadEndpoint`, the IPv4/IPv6 and peer-relay outbound metrics, and the `connCounter` update at `endpoint.go:1249`. So any second destination has to either copy that block or skip it. The PR skips it. Bytes sent to the alternate address never reach the outbound counters or the connection counter, and the debug page (`debughttp.go:149`) still shows only `bestAddr`.

From `endpoint.go:1252`:

```go
if hasUDPTransport && altAddr.ap.IsValid() {
	// Best-effort duplicate send; WireGuard drops the duplicate packets.
	de.c.sendUDPBatch(flow, altAddr, buffs, offset)   // ← no metrics, no connCounter, not visible in debug
}
```

> 🧭 **Alternative:** If card 1 is fixed by changing the trust rule, this send goes away. If a direct-to-direct dual send stays, first pull the per-address work (metrics plus `connCounter`) into a helper that takes an `epAddr` and a flag for whether errors count. Call it for both destinations, and show the alternate address next to `Best:` on the debug page.