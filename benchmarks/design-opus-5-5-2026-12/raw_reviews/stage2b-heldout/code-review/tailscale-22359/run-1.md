The branch does not compile, and I found six other problems. The build failure is in the merge commit (c76cc74): main had added a `forceMirror` argument to `addrForSendLocked` in ee54083, and the PR's call site still uses the old one-argument form. `gofmt -l` also flags `endpoint.go`. Following the review instructions, I did not run a separate verification pass.

8 findings (5 🔴 Important, 3 🟡 Nit):

1. 🔴 Important `wgengine/magicsock/endpoint.go:1182`: The package does not build, so every magicsock test fails, including the new Test_endpoint_altAddr. `send` calls `de.addrForSendLocked(now)` with one argument, but after the merge from main (ee54083) the signature is `addrForSendLocked(now mono.Time, forceMirror bool)`. The merge also drops the mirror-to-DERP behaviour for retried hybrid handshakes that main added. Fix: call `de.addrForSendLocked(now, forceMirror)`.

   Failure scenario: `go build ./wgengine/magicsock` gives 'not enough arguments in call to de.addrForSendLocked'. If someone fixes the build by passing false, retried handshakes are no longer mirrored over DERP, which undoes ee54083.

2. 🔴 Important `wgengine/magicsock/endpoint.go:196`: Double-sending can run indefinitely while bestAddr is healthy. noteAltAddrLocked treats `bestAddrAt` as the last time bestAddr answered, but only pongs update it. With heartbeatDisabled, noteRecvActivity keeps `trustBestAddrUntil` fresh from data packets and never touches `bestAddrAt`. Fix: also count recent receive activity on bestAddr as liveness (for example, update or check a timestamp in noteRecvActivity), or cap the total time alt can stay active.

   Failure scenario: Heartbeat is disabled and the peer is reachable on A (bestAddr, data flowing, trust refreshed by receives) and also on B, which answers occasional call-me-maybe or discovery pings. Each B pong sees bestAddrAt older than pingAt and resets altAddrUntil, so every data packet keeps going out twice, doubling upstream bandwidth.

3. 🔴 Important `wgengine/magicsock/endpoint.go:1256`: The comment says errors from the extra send are ignored, but sendUDPBatch still calls `c.maybeRebindOnWriteError(err)` on failure, and a GSO-disabled error flips the socket-wide GSO state. A failure on the speculative alt path can therefore rebind the whole Conn. Fix: use a send variant that skips the rebind/GSO side effects for the alt path, or at least make sure a failure there cannot trigger a rebind.

   Failure scenario: The alt address is in a family or route where writes fail with an error that shouldRebind accepts (for example EPERM or a bad socket after a network change). The duplicate send triggers Conn.Rebind and drops traffic on the working primary path.

4. 🔴 Important `wgengine/magicsock/endpoint.go:615`: An alt address keeps getting traffic after the peer removes it from its endpoints. deleteEndpointLocked clears bestAddr when it matches the deleted endpoint, but it never clears altAddr. Fix: in deleteEndpointLocked, call clearAltAddrLocked when `de.altAddr == epAddr{ap: ep}`.

   Failure scenario: B answers a ping and becomes altAddr. A netmap update then drops B from the peer's endpoints. For up to trustUDPAddrDuration (6.5s), every packet is still duplicated to the stale address B.

5. 🔴 Important `wgengine/magicsock/endpoint.go:1787`: A disco key change leaves the old altAddr in place, so duplicates keep going to an address from the old session. changedActiveDiscoLocked sets trust to 0 and invalidates the disco path, but it does not clear altAddr (clearBestAddrLocked does). Fix: call clearAltAddrLocked in changedActiveDiscoLocked, and also in the other path-invalidation spots.

   Failure scenario: The peer restarts with a new disco key while an alt is active. Packets keep being sent to the old alternate address until altAddrUntil expires, even though nothing about it was confirmed for the new session.

6. 🟡 Nit `wgengine/magicsock/endpoint.go:2093`: An alt address that keeps answering never becomes bestAddr, which contradicts the doc comment ('the first reply decides which one becomes bestAddr'). Every later pong from alt only takes the noteAltAddrLocked branch and extends the double-send window, and alt is promoted only after bestAddr's trust runs out. Fix: promote alt when it answers again and bestAddr still has not replied, or correct the comment.

   Failure scenario: The peer switches networks, so A is dead and B is alive. B answers at t=0 and again at t=2s, but packets keep going to dead A and to B until A's trust expires at up to 6.5s. Half the sends are wasted, and the stall is not shortened as the comment says it would be.

7. 🟡 Nit `wgengine/magicsock/endpoint.go:1255`: The duplicate packets sent to altAddr are not counted. Neither the outbound packet/byte metrics nor the connCounter update are applied to the alt send, so the extra traffic is invisible in stats. Fix: account for the alt send the same way the primary udpAddr send is accounted.

   Failure scenario: During a dual-send window the host sends twice the packets, but outboundPacketsIPv4Total and the conn counters show only half, which misleads anyone debugging bandwidth.

8. 🟡 Nit `wgengine/magicsock/endpoint.go:102`: The file is not gofmt-clean: the new `altAddr` and `altAddrUntil` fields share an alignment block with `sentPing`, `endpointState` and `isCallMeMaybeEP`, and the columns no longer line up. `gofmt -l` lists endpoint.go, which fails CI's gofmt check. Fix: run gofmt, or separate the new fields with a blank line.

   Failure scenario: `gofmt -l wgengine/magicsock/` prints endpoint.go, so the repo's format/lint check fails.