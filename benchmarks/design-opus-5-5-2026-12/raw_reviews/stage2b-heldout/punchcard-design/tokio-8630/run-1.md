## 🟠 Reshape #1 before merge.

Move clearing the leftover buffer back to the framers that own it. Once that is done, the duplicated reserve-step constant is the only note left.

The split is the problem here. The codec now decides when to drop bytes from a buffer that belongs to whatever is calling it. That decision is made twice: once inside `LengthDelimitedCodec::decode_eof` and once in `UdpFramed::poll_next`. The 64 KiB reserve cap is also written out in two places in the same file.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Codec clears a buffer it doesn't own, which `UdpFramed` already clears | `tokio-util/src/codec/length_delimited.rs:622` |
| 2 | 🟡 DESIGN NOTE | The 64 KiB reserve-step limit is defined twice in one file | `tokio-util/src/codec/length_delimited.rs:574` |

---

### 🟠 1 · Codec clears a buffer it doesn't own, which `UdpFramed` already clears

`tokio-util/src/codec/length_delimited.rs:622` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

The rule "throw away leftover bytes when a datagram doesn't form a complete frame" now lives in two layers. Every `FramedRead`/`Framed` user of this public codec gets the datagram behaviour too, even on stream sources.

In `tokio-util/src/codec/length_delimited.rs:612-629`, the codec's `decode_eof` now clears the caller's buffer:

```rust
Ok(None) => {
    self.state = DecodeState::Head;
    src.clear();                                   // ← codec empties the framer's buffer
    Err(io::Error::other("bytes remaining on stream"))
}
```

The same diff already has `UdpFramed` clear its own read buffer on both outcomes, at `tokio-util/src/udp/frame.rs:83-91`:

```rust
Ok(None) => {
    pin.is_readable = false;
    pin.rd.clear();                                // ← transport owns the datagram reset
}
Err(err) => {
    pin.is_readable = false;
    pin.rd.clear();                                // ← second copy of the same rule
    return Poll::Ready(Some(Err(err)));
}
```

That `src` is the `FramedImpl` buffer whenever the codec runs under `FramedRead`. `FramedImpl` moves to a paused state after an error and lets reading resume (`tokio-util/src/codec/framed_impl.rs:164-170`).

The `Decoder` trait docs leave it to the decoder to decide about "resetting the entire internal state" after EOF (`tokio-util/src/codec/decoder.rs:28-31`). Resetting `self.state` is covered by that. Clearing a buffer the caller owns is not internal state, so the trait docs don't justify it.

> 🧭 **Alternative:** Delete `src.clear()` from `LengthDelimitedCodec::decode_eof`. Keep the datagram-boundary reset only in `UdpFramed`, which already clears `rd` on `Ok(None)` and on `Err`. The codec keeps resetting just its own `DecodeState`, and each framer stays in charge of its own buffer.

---

### 🟡 2 · The 64 KiB reserve-step limit is defined twice in one file

`tokio-util/src/codec/length_delimited.rs:574` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Steve McConnell (*Code Complete*).

The limit on how much buffer to grow per step is one policy, but it is declared as two separate local constants. If someone changes one, `decode_head` and `decode_data` quietly drift apart.

In `tokio-util/src/codec/length_delimited.rs:565-576`:

```rust
const MAX_STEP_RESERVE: usize = 64 * 1024;          // ← copy 1, inside decode_head
let needed = n.saturating_sub(src.len());
src.reserve(cmp::min(needed, MAX_STEP_RESERVE));
...
if src.len() < n {
    const MAX_STEP_RESERVE: usize = 64 * 1024;      // ← copy 2, inside decode_data
    let needed = n - src.len();
    src.reserve(cmp::min(needed, MAX_STEP_RESERVE));
```

> 🧭 **Alternative:** Declare `MAX_STEP_RESERVE` once at module level, next to the codec. Better still, put the `min(needed, MAX_STEP_RESERVE)` reserve in one private helper that both `decode_head` and `decode_data` call, so the limit and the way it's applied have a single home.