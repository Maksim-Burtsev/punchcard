## 🟠 Reshape #1 before merge.

Before merging, take the datagram-recovery policy out of the generic `LengthDelimitedCodec::decode_eof` and leave it in `UdpFramed`. Card #2 is a small cleanup that doesn't block the merge.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Generic codec now discards the buffer and frame state at EOF to serve one caller, `UdpFramed` | `tokio-util/src/codec/length_delimited.rs:621` |
| 2 | 🟡 DESIGN NOTE | Reserve cap duplicated as two local constants | `tokio-util/src/codec/length_delimited.rs:574` |

---

### 🟠 1 · Generic codec now discards the buffer and frame state at EOF to serve one caller, `UdpFramed`

`tokio-util/src/codec/length_delimited.rs:621` · Every `FramedRead` user of `LengthDelimitedCodec` now runs datagram-only recovery that empties the caller's buffer and resets the frame state. The `Decoder` contract says sources can be resumed after EOF, and `UdpFramed` already clears its own buffer, so two layers now decide what happens to the buffer.

*Principle:* **Fix the fault, not the symptom** — Steve McConnell (*Code Complete*), Mark Seemann (*Code That Fits in Your Head*).

<details>
<summary>Evidence</summary>

The codec's `decode_eof` (`length_delimited.rs:614-629`) now resets state and clears the buffer it was handed:

```rust
Ok(None) => {
    self.state = DecodeState::Head;   // ← drops the in-progress Data(N)
    src.clear();                      // ← codec empties the caller's buffer
    Err(io::Error::other("bytes remaining on stream"))
}
Err(err) => {
    self.state = DecodeState::Head;   // ← resets state but keeps src, unlike the branch above
    Err(err)
}
```

The trait's documentation (`decoder.rs:131-133`) puts frames across EOF in scope: *"…or if you need to construct frames _across_ eof boundaries on sources that can be resumed."* The generic driver is built for that (`framed_impl.rs:178-179`): *"If the underlying AsyncRead is resumable, we may continue after an EOF…"*. Meanwhile `UdpFramed` already takes care of the datagram boundary itself (`udp/frame.rs:87-90`):

```rust
Err(err) => {
    pin.is_readable = false;
    pin.rd.clear();          // ← the datagram layer already throws away its buffer
    return Poll::Ready(Some(Err(err)));
}
```

The rule "each datagram is self-contained, so drop partial state" belongs to `UdpFramed`. Putting it in the shared codec applies it to stream callers that never asked for it.

</details>

> 🧭 **Alternative:** Delete `src.clear()` and the state resets from `LengthDelimitedCodec::decode_eof`, keeping the base-version behaviour. Keep the datagram reset in `UdpFramed` (it already clears `rd` at `udp/frame.rs:89`). If `UdpFramed` also needs the codec's frame state reset, add an explicit, documented seam for that instead of a side effect of `decode_eof`.

---

### 🟡 2 · Reserve cap duplicated as two local constants

`tokio-util/src/codec/length_delimited.rs:574` · The 64 KiB step limit is declared twice, in `decode_head` (`:565`) and `decode_data` (`:574`). If someone tunes one and not the other, the header step and the payload step grow the buffer by different amounts.

*Principle:* **Treat duplicated knowledge as a defect** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

<details>
<summary>Evidence</summary>

`length_delimited.rs:563-567` and `:572-577`:

```rust
// decode_head
const MAX_STEP_RESERVE: usize = 64 * 1024;          // ← copy 1
let needed = n.saturating_sub(src.len());
src.reserve(cmp::min(needed, MAX_STEP_RESERVE));

// decode_data
const MAX_STEP_RESERVE: usize = 64 * 1024;          // ← copy 2
let needed = n - src.len();
src.reserve(cmp::min(needed, MAX_STEP_RESERVE));
```

Both copies are the same reserve-toward-`n` step, written out twice with slightly different subtraction.

</details>

> 🧭 **Alternative:** Move `MAX_STEP_RESERVE` up to one module-level constant next to the codec, and have `decode_head` and `decode_data` share one small "reserve toward `n`, capped" helper.