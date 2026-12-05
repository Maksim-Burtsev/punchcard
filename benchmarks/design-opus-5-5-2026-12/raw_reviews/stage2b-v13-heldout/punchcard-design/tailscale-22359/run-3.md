## 🟠 Reshape #1 before merge.

The design problem is where the change keeps its state, not the dual-send idea itself. Move the "best address is silent, another address answered" signal into the existing trust model, or at least into the one function that picks send addresses, then rerun `/punchcard`.

### 🟠 1 · The new alternate address is a second, private path-trust record

`wgengine/magicsock/endpoint.go:207` · `altAddr` comes with its own trust deadline, kept apart from `bestAddr`/`trustBestAddrUntil` and from `endpointState`. Any code that changes or reads path state now has to know about it and clear it by hand.

*Principle:* **One authoritative home per fact** — Martin Kleppmann & Chris Riccomini (*Designing Data-Intensive Applications*), Martin Fowler (*Refactoring*).

<details>
<summary>Evidence</summary>

`noteAltAddrLocked` (`endpoint.go:190`) builds a second trusted path with its own expiry. It reuses the same constant that controls `trustBestAddrUntil`:

```go
de.altAddr = alt
de.altAddrUntil = now.Add(trustUDPAddrDuration)   // ← second trust window, parallel to trustBestAddrUntil
```

The send decision is also split. `send()` now combines two selectors, `addrForSendLocked` and `altAddrForSendLocked` (`endpoint.go:1182-1183`, `endpoint.go:215`). `addrForSendLocked` already carries `// TODO(val): Rewrite the addrFor*Locked() variations to share code.` (`endpoint.go:696`). Other readers of path state can't see the new field. The heartbeat (`endpoint.go:993`) pings only the result of `addrForSendLocked(now, false)`, and `debughttp.go:149` shows only `bestAddr`.

The new record is kept in sync only where the author added calls to `clearAltAddrLocked()` (`:167`, `:1947`, `:2120`). The other code that changes an address leaves it alone. For example, `deleteEndpointLocked` (`endpoint.go:609-624`) removes the address from `endpointState` and resets `bestAddr`, but never touches `altAddr`:

```go
delete(de.endpointState, ep)
if de.bestAddr.epAddr == asEpAddr {
    de.setBestAddrLocked(addrQuality{})   // ← altAddr cleared only if bestAddr changes, never when alt itself is deleted
}
```

</details>

> 🧭 **Alternative:** Treat "a different direct address answered a ping that `bestAddr` has not answered since" (`bestAddrAt` is not after `sp.at`, as checked at `endpoint.go:194`) as evidence that `bestAddr` is no longer trusted. Reset `trustBestAddrUntil` the way `changedActiveDiscoLocked` does (`endpoint.go:1787`), so the existing promotion branch (`:2092`) and mirroring in `addrForSendLocked` take over. That removes `altAddr`/`altAddrUntil`. If dual-send has to stay, have `addrForSendLocked` return the alternate address, so one function decides send targets, and clear it in `deleteEndpointLocked`.