## 🟠 Reshape #1 before merge.

One thing to fix before merge: decide which layer owns throwing away a bad datagram. Right now both `UdpFramed` and the codec do it, and the `UdpFramed` change goes against the type's own public documentation. The duplicated reserve constant is a small cleanup that can go in the same pass.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Datagram-discard policy now has two owners, overriding `UdpFramed`'s documented decoder contract | `tokio-util/src/udp/frame.rs:87` |
| 2 | 🟡 DESIGN NOTE | Incremental-reserve rule duplicated as two local `MAX_STEP_RESERVE` copies | `tokio-util/src/codec/length_delimited.rs:574` |

---

### 🟠 1 · Datagram-discard policy now has two owners, overriding `UdpFramed`'s documented decoder contract

`tokio-util/src/udp/frame.rs:87` · *Principle:* **Treat duplicated knowledge as a defect on sight; conform to how the codebase already solves this** — John Ousterhout (*A Philosophy of Software Design*), Dave Thomas & Andy Hunt (*The Pragmatic Programmer*).

`UdpFramed<C, T>` is a public type that works with any `C: Decoder`. Its docs already say the decoder decides whether a malformed datagram gets thrown away. This diff makes the transport always throw it away instead, and leaves that documentation unchanged and now untrue. Anyone writing their own codec loses the documented option to drop only the bad frame and keep decoding the rest of the datagram. The policy also now lives in two places that can drift apart.

`tokio-util/src/udp/frame.rs:27-29` (unchanged by this diff) states the contract:

```rust
/// `Ok(None)`. If a decoder wants to discard a malformed datagram and continue
/// receiving later datagrams, it should consume or clear the remaining bytes   // ← decoder owns the discard
/// from the buffer before returning `Err`.
```

`tokio-util/src/udp/frame.rs:87-91` now makes that decision for every codec:

```rust
Err(err) => {
    pin.is_readable = false;   // ← transport overrides the decoder's choice
    pin.rd.clear();
    return Poll::Ready(Some(Err(err)));
}
```

`tokio-util/src/codec/length_delimited.rs:620-628` also clears the buffer itself, which is the documented approach. But it only does this in one of its two error branches, so the codec's behavior differs depending on which error it hit:

```rust
Ok(None) => {
    self.state = DecodeState::Head;
    src.clear();               // ← codec-side discard (the documented approach)
    Err(io::Error::other("bytes remaining on stream"))
}
Err(err) => {
    self.state = DecodeState::Head;   // ← no clear here; relies on UdpFramed's clear
    Err(err)
}
```

> 🧭 **Alternative:** Keep the decoder as the only owner, as documented:
> - Revert `UdpFramed::poll_next`'s `Err` branch to its previous propagate-only shape.
> - Make `LengthDelimitedCodec::decode_eof` reset `state` and clear `src` in both error branches, so the codec meets the existing contract by itself.
>
> If the transport is really meant to own discards from now on, make that an explicit public-contract change instead:
> - Rewrite `frame.rs:27-29` to say so.
> - Remove the codec-side `src.clear()` so only one place holds the policy.

---

### 🟡 2 · Incremental-reserve rule duplicated as two local `MAX_STEP_RESERVE` copies

`tokio-util/src/codec/length_delimited.rs:574` · *Principle:* **Treat duplicated knowledge as a defect on sight** — Steve McConnell (*Code Complete*), Martin Fowler (*Refactoring*).

The 64 KiB per-step limit and the "reserve the smaller of what's needed and the step" rule are written out twice, once in `decode_head` and once in `decode_data`. The allocation bound the PR is meant to add only holds if both copies stay in sync. If someone later tunes one copy, header-time and body-time reservation quietly start following different limits.

`tokio-util/src/codec/length_delimited.rs:565-567` and `:574-576`:

```rust
const MAX_STEP_RESERVE: usize = 64 * 1024;          // ← copy 1 (decode_head)
let needed = n.saturating_sub(src.len());
src.reserve(cmp::min(needed, MAX_STEP_RESERVE));
...
    const MAX_STEP_RESERVE: usize = 64 * 1024;      // ← copy 2 (decode_data)
    let needed = n - src.len();
    src.reserve(cmp::min(needed, MAX_STEP_RESERVE));
```

> 🧭 **Alternative:** Hoist a single module-level `const MAX_STEP_RESERVE` and one private helper, for example `fn reserve_step(n: usize, src: &mut BytesMut)`, and call it from both `decode_head` and `decode_data`. That way the cap is defined in one place.