## 🟠 Reshape #1…#2 before merge.

Before merge, make the "silent best address" signal end the existing `trustBestAddrUntil` window instead of adding a second, parallel path-selection state machine. Then route the extra send through the same send-target and accounting path as the primary send.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | A second "uncertain best path" state machine sits beside the trust window that already owns that decision | `wgengine/magicsock/endpoint.go:2097` |
| 2 | 🟡 DESIGN NOTE | The alternate send target is a second `addrFor*Locked` variant with its own send block that skips the primary path's accounting | `wgengine/magicsock/endpoint.go:1256` |

---

### 🟠 1 · A second "uncertain best path" state machine sits beside the trust window that already owns that decision

`wgengine/magicsock/endpoint.go:2097` · *Principle:* **Fix the fault, not the symptom** — Steve McConnell (*Code Complete*), Diomidis Spinellis (*Code Reading*).

The real fault is that `trustBestAddrUntil` ignores clear evidence that `bestAddr` has gone silent. The PR leaves that alone and adds `altAddr`/`altAddrUntil`, a second timed freshness state with its own expiry. That state has to be cleared by hand in three places, and every future change to path selection in `endpoint` has to keep it in step with the trust window.

`handlePongConnLocked` now runs two separate policies on the same pong. `wgengine/magicsock/endpoint.go:2092-2097`:

```go
bestUntrusted := now.After(de.trustBestAddrUntil)          // ← existing policy: is bestAddr trusted?
if !bestUntrusted && !betterAddr(thisPong, de.bestAddr) && thisPong.epAddr != de.bestAddr.epAddr {
	de.noteAltAddrLocked(thisPong.epAddr, sp.at, now)      // ← new parallel policy with its own clock
}
```

The new state has its own expiry clock, `wgengine/magicsock/endpoint.go:207`:

```go
de.altAddrUntil = now.Add(trustUDPAddrDuration)            // ← second clock built on the same constant as the trust window
```

The endpoint already handles "we're unsure about `bestAddr`". When `trustBestAddrUntil` has passed, `addrForSendLocked` keeps sending to `bestAddr` and also mirrors to DERP (`wgengine/magicsock/endpoint.go:697-716`). `send()` starts new disco pings (`:1196`). The next pong from any path is then promoted through `bestUntrusted` (`:2092`, `:2099`). The new state also has to be cleared in `setBestAddrLocked` (`:167`), `clearBestAddrLocked` (`:1947`) and the pong path (`:2120`). That is three hand-maintained doors into one invariant.

> 🧭 **Alternative:** Delete `altAddr`, `altAddrUntil`, `noteAltAddrLocked`, `altAddrForSendLocked` and the clears added at `:167`, `:1947` and `:2120`. In `handlePongConnLocked`, if a different direct address answers a ping sent at `sp.at` and `de.bestAddrAt` is not after `sp.at`, treat `bestAddr` as untrusted. That can be done by expiring `trustBestAddrUntil` or by counting it as `bestUntrusted` for this decision, so the existing promotion and re-probing logic handles the switch. "Don't declare `bestAddr` dead too early" still holds: in the untrusted state `addrForSendLocked` keeps sending to `bestAddr`, and `betterAddr` on later pongs can bring it back. If you want to keep the dual-send-only behavior, make it a mode of the trust window, such as an explicit "contested" state on `addrQuality`/`trustBestAddrUntil`, not a separate pair of fields with their own lifetime.

---

### 🟡 2 · The alternate send target is a second `addrFor*Locked` variant with its own send block that skips the primary path's accounting

`wgengine/magicsock/endpoint.go:1256` · *Principle:* **Don't Repeat Yourself** — Dave Thomas & Andy Hunt (*The Pragmatic Programmer*), Steve McConnell (*Code Complete*).

Choosing where to send is now split between `addrForSendLocked` and a new sibling, `altAddrForSendLocked` (`:215`). The file already flags this kind of split as debt at `wgengine/magicsock/endpoint.go:696`:

```go
// TODO(val): Rewrite the addrFor*Locked() variations to share code.
```

`send()` then gets a second, separate UDP send block, `wgengine/magicsock/endpoint.go:1252-1257`:

```go
if hasUDPTransport && altAddr.ap.IsValid() {
	// Best-effort duplicate send; WireGuard drops the duplicate packets.
	...
	de.c.sendUDPBatch(flow, altAddr, buffs, offset)        // ← no per-family metrics / connCounter, unlike the primary block above
}
```

The primary UDP block right above it (`:1222-1250`) records `outboundPackets*`/`outboundBytes*` metrics and calls `connCounter`. The duplicate path does neither, so the two blocks will keep drifting apart as per-path accounting changes.

> 🧭 **Alternative:** If any dual-send survives card #1, have `addrForSendLocked` return every UDP target. Then have `send()` run one loop that sends to each target and records metrics and `connCounter` for each. Only the "a send error marks the endpoint bad" step should stay specific to the primary target.