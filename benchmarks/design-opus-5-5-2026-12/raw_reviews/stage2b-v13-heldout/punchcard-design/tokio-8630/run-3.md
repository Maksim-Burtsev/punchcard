## 🟡 Right shape, notes #1–#2.

The design is sound and can merge. Both notes are cleanups inside `tokio-util`; address them in this PR or a follow-up.

Each fix sits inside the component it belongs to. The codec now resets its own decode state in `decode_eof`, which is how `LinesCodec` already handles `next_index` (`tokio-util/src/codec/lines_codec.rs:169`), and `UdpFramed` handles datagram and send recovery itself. Two smaller issues remain: the new reserve cap is defined twice, and buffer cleanup after a failed datagram is split between the codec and `UdpFramed`.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN NOTE | Reserve cap is defined twice as separate local constants | `tokio-util/src/codec/length_delimited.rs:565` |
| 2 | 🟡 DESIGN NOTE | Buffer cleanup after a failed datagram is split between codec and `UdpFramed` | `tokio-util/src/codec/length_delimited.rs:620` |

---

### 🟡 1 · Reserve cap is defined twice as separate local constants

`tokio-util/src/codec/length_delimited.rs:565` · The 64 KiB allocation cap exists as two unrelated `const`s, one in `decode_head` and one in `decode_data`. Anyone who changes one has to remember the other, or the two paths will grow the buffer differently.

*Principle:* **Treat duplicated knowledge as a defect** — Dave Thomas & Andy Hunt (*The Pragmatic Programmer*), Martin Fowler (*Refactoring*).

<details>
<summary>Evidence</summary>

`decode_head` (`length_delimited.rs:565`) and `decode_data` (`length_delimited.rs:574`) each declare the same knob:

```rust
const MAX_STEP_RESERVE: usize = 64 * 1024;          // :565 ← copy 1
let needed = n.saturating_sub(src.len());
src.reserve(cmp::min(needed, MAX_STEP_RESERVE));
// ...
    const MAX_STEP_RESERVE: usize = 64 * 1024;      // :574 ← copy 2
    let needed = n - src.len();
    src.reserve(cmp::min(needed, MAX_STEP_RESERVE));
```

The crate's usual pattern for a buffer-sizing constant is a single module-level `const`, e.g. `tokio-util/src/udp/frame.rs:55`: `const INITIAL_RD_CAPACITY: usize = 64 * 1024;`. The cap also departs from the full-frame reservation strategy shown in the `Decoder` trait's buffer-management docs (`tokio-util/src/codec/decoder.rs:91-115`). That makes it worth having one named place that explains the choice.

</details>

> 🧭 **Alternative:** Move a single `const MAX_STEP_RESERVE` to module scope in `length_delimited.rs` and route both call sites through one small helper, e.g. `fn reserve_step(src, needed)`. Keep the existing `saturating_sub` behaviour in the head path.

---

### 🟡 2 · Buffer cleanup after a failed datagram is split between codec and `UdpFramed`

`tokio-util/src/codec/length_delimited.rs:620` · The codec now clears the caller's buffer on one error branch and resets state on another branch where it is already `Head`. Meanwhile `UdpFramed` clears the same buffer on every outcome. As a result, two components each partly own one cleanup rule.

*Principle:* **Keep the complexity on the implementer's side of the interface / one owner per rule** — John Ousterhout (*A Philosophy of Software Design*), Kent Beck (*Implementation Patterns*).

<details>
<summary>Evidence</summary>

Codec side (`length_delimited.rs:620-628`):

```rust
Ok(None) => {
    self.state = DecodeState::Head;
    src.clear();                       // ← codec discards caller-owned bytes
    Err(io::Error::other("bytes remaining on stream"))
}
Err(err) => {
    self.state = DecodeState::Head;    // ← already Head: decode() only errors via decode_head at :590
    Err(err)
}
```

`UdpFramed` side (`tokio-util/src/udp/frame.rs:83-91`) clears `rd` on both `Ok(None)` and `Err`:

```rust
Ok(None) => { pin.is_readable = false; pin.rd.clear(); }
Err(err) => { pin.is_readable = false; pin.rd.clear(); return Poll::Ready(Some(Err(err))); }
```

`decode` can only return an error from `decode_head(src)?` while `self.state` is `Head` (`length_delimited.rs:589-597`), so the reset at `:626` changes nothing. The `Decoder` docs say an error means "the stream is now corrupt and should be terminated" (`decoder.rs:78-80`). That leaves what to do with the leftover buffer to the framing layer, and `UdpFramed` already does it.

</details>

> 🧭 **Alternative:** In `decode_eof`, keep only the `self.state = DecodeState::Head` reset on the truncated-payload branch. Remove `src.clear()` and the redundant `Err` branch, and leave buffer cleanup to `UdpFramed` (`frame.rs:83-91`) and `FramedImpl`.