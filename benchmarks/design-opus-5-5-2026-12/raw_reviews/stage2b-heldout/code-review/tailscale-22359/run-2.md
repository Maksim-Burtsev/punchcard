8 findings (5 🔴 Important, 3 🟡 Nit):

1. 🔴 Important `wgengine/magicsock/endpoint.go:1182`: The package does not compile. `endpoint.send` calls `de.addrForSendLocked(now)` with one argument, but the signature is still `addrForSendLocked(now mono.Time, forceMirror bool)` (line 697). This also drops the `forceMirror` behavior that `send` receives from magicsock.go:1545-1560. Fix: call `de.addrForSendLocked(now, forceMirror)`.

   Failure scenario: `go build ./wgengine/magicsock` fails with "not enough arguments in call to de.addrForSendLocked". If the build error were silenced by changing the signature instead, packets that must be mirrored to DERP (forceMirror=true) would no longer be mirrored.

2. 🔴 Important `wgengine/magicsock/endpoint.go:2093`: Dual-send turns on while bestAddr is healthy. `noteAltAddrLocked` treats bestAddr as silent whenever `bestAddrAt` is older than the alt ping's send time. `bestAddrAt` only changes when bestAddr answers a disco pong, so it is often seconds old: between heartbeats (3s), when the session is idle, and always when heartbeat is disabled, because `noteRecvActivity` (around line 653) extends `trustBestAddrUntil` without updating `bestAddrAt`. Fix: only enable alt when bestAddr was pinged at or before `sp.at` and has not answered that ping, for example by tracking the last ping sent to bestAddr. Also treat received WireGuard traffic from bestAddr as liveness.

   Failure scenario: A peer sends CallMeMaybe, or heartbeat is disabled. Pings go to other endpoints while bestAddr's last pong is 2 seconds old. A secondary address answers, and every data packet is then sent twice, to bestAddr and the alt, for up to 6.5s even though bestAddr is working. This doubles bandwidth and repeats on each discovery round.

3. 🔴 Important `wgengine/magicsock/endpoint.go:1256`: The alt send's errors are not fully ignored. `sendUDPBatch` calls `c.maybeRebindOnWriteError(err)` internally, so a write error to the alt address can rebind the whole Conn. The comment says errors "must not mark udpAddr as bad or fail the send", but the side effects affect every peer. Fix: use a send path that skips the rebind logic for the duplicate send, or check the error before it triggers a rebind.

   Failure scenario: The alt is an IPv6 address the local host can't reach right now, and the write returns an error that `shouldRebind` accepts. Every duplicate send then tries `c.Rebind()` (throttled), which disrupts all peers while the primary path is fine.

4. 🔴 Important `wgengine/magicsock/endpoint.go:624`: A deleted endpoint can still receive packets. `deleteEndpointLocked` removes the endpoint from `endpointState` and clears bestAddr if it matches. If the deleted address is `altAddr`, nothing clears it. Fix: in `deleteEndpointLocked`, clear `altAddr` when it equals `epAddr{ap: ep}`.

   Failure scenario: A netmap update removes the alt address from the peer's endpoints while dual-send is active. Data packets keep going to the removed address until `altAddrUntil` expires, up to 6.5s.

5. 🔴 Important `wgengine/magicsock/endpoint.go:1783`: Dual-send can continue after the peer's disco key changes. `changedActiveDiscoLocked` keeps bestAddr and resets trust, but it leaves `altAddr` set, and the alt was confirmed by a pong under the old disco key. Fix: call `clearAltAddrLocked()` in `changedActiveDiscoLocked` or `invalidateDiscoPathLocked`.

   Failure scenario: The peer restarts with a new disco key while an alt is active. Packets keep going to the alt from the old session until the window expires, even though path validation was meant to restart.

6. 🟡 Nit `wgengine/magicsock/endpoint.go:1256`: Traffic sent to the alt address is not counted. The duplicate `sendUDPBatch` does not update the outbound IPv4/IPv6 packet and byte metrics or call `connCounter`, while the primary path does both. Fix: account for the alt send the same way as the primary send, or document that it is intentionally excluded.

   Failure scenario: During a 6.5s dual-send window, the outbound metrics and per-connection counters report about half of the bytes actually sent.

7. 🟡 Nit `wgengine/magicsock/endpoint.go:2096`: Non-discovery pings can start dual-send. The new branch runs for pongs of every ping purpose, including `pingCLI` and `pingHeartbeatForUDPLifetime`. A user's `tailscale ping`, or a UDP-lifetime probe that reaches a non-best direct address, can switch data traffic to dual-send. Fix: limit `noteAltAddrLocked` to `pingDiscovery` (and possibly `pingHeartbeat`).

   Failure scenario: A CLI ping is answered by a non-best address while bestAddr's last pong is older than the ping. Data packets are then duplicated for 6.5s.

8. 🟡 Nit `wgengine/magicsock/endpoint.go:103`: The struct is not gofmt-clean. The new `altAddr` and `altAddrUntil` fields sit right before `sentPing`, `endpointState` and the other fields with no blank line, so they form one alignment group, but the existing fields keep their old column alignment. Fix: run gofmt, or put a blank line after `altAddrUntil`.

   Failure scenario: `gofmt -l` reports endpoint.go, which fails the repo's formatting check in CI.