7 findings (4 🔴 Important, 3 🟡 Nit):

1. 🔴 Important `wgengine/magicsock/endpoint.go:1182`: The package does not compile. `send` calls `de.addrForSendLocked(now)` with one argument, but `addrForSendLocked` still takes `(now mono.Time, forceMirror bool)` (line 697). This change also drops the `forceMirror` behavior: `forceMirror` is set in magicsock.go:1545-1560 to make `send` mirror over DERP. Fix: call `de.addrForSendLocked(now, forceMirror)` again.

   Failure scenario: `go build ./wgengine/magicsock` fails with 'not enough arguments in call to de.addrForSendLocked'. If the signature were changed to make it compile, forced DERP mirroring would stop, and peers that need it would lose packets.

2. 🔴 Important `wgengine/magicsock/endpoint.go:1256`: Errors from the extra send are not really ignored. `sendUDPBatch` calls `c.maybeRebindOnWriteError(err)` and logs or switches GSO off on a GSO error, so a failed write to the alternate address can still rebind the shared sockets. The comment says alt-path errors must not affect the primary send. Fix: use a send path for the duplicate that has no side effects, or skip the rebind logic for best-effort sends.

   Failure scenario: The alternate address is a stale or unroutable IPv6 address that returns EPERM or a network-unreachable error. `maybeRebindOnWriteError` rebinds the socket that `udpAddr` also uses, which interrupts the primary path that was working.

3. 🔴 Important `wgengine/magicsock/endpoint.go:615`: The alternate address is not cleared when that endpoint is removed. `deleteEndpointLocked` clears `bestAddr` when it matches the deleted endpoint, but it never checks `altAddr`. Fix: in `deleteEndpointLocked`, call `clearAltAddrLocked()` when `de.altAddr == asEpAddr`.

   Failure scenario: A netmap update (`updateFromNode`) or a CallMeMaybe pruning removes the peer endpoint that is currently `altAddr`. For up to `trustUDPAddrDuration` (6.5s), every data packet is still copied to an address that is no longer the peer's.

4. 🔴 Important `wgengine/magicsock/endpoint.go:194`: The test for a silent `bestAddr` compares `bestAddrAt` with the ping send time. A healthy `bestAddr` therefore counts as silent whenever another candidate's pong arrives before `bestAddr`'s pong for the same round. Full ping rounds ping all candidates at the same moment, so a faster non-best address that answers first starts the dual send. Fix: also require that `bestAddr` has an outstanding ping older than some RTT-based threshold, or that a pong is overdue, before recording `altAddr`.

   Failure scenario: `bestAddr` is a private LAN address (preferred by `betterAddr`), and a public candidate answers first in the same `sendDiscoPingsLocked` round. `altAddr` is set and traffic is sent twice until `bestAddr`'s pong arrives. This repeats on every full ping round, and if `bestAddr`'s pong is lost, the double traffic lasts up to 6.5s while the path is healthy.

5. 🟡 Nit `wgengine/magicsock/endpoint.go:1252`: Metrics and the connection counter miss the duplicate traffic. The extra `sendUDPBatch` to `altAddr` skips the `outboundPackets*/outboundBytes*` metrics and the `connCounter` update that the primary path records. Fix: record the duplicate sends, or document clearly that they are not counted.

   Failure scenario: During a network change, twice the UDP bytes leave the host, but client metrics and per-connection stats show only half. Debugging data use or bandwidth becomes misleading.

6. 🟡 Nit `wgengine/magicsock/endpoint.go:102`: The struct fields are not gofmt-formatted. The new `altAddr` and `altAddrUntil` lines sit in the same alignment block as `sentPing`, `endpointState` and `isCallMeMaybeEP`, which keep the old wider column. Fix: run gofmt on endpoint.go, or separate the new fields with a blank line.

   Failure scenario: The repository's gofmt or `go vet` style CI check flags endpoint.go as not formatted.

7. 🟡 Nit `wgengine/magicsock/endpoint_test.go:1367`: The helper's doc comment names the wrong parameter. It says 'a ping sent pingAfter ago', but the parameter is `pingedAgo`. Fix: update the comment.

   Failure scenario: A reader looking for `pingAfter` won't find it and may misread how the helper is called.