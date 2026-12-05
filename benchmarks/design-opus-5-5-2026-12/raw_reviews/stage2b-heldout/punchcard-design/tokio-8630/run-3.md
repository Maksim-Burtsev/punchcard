## 🟠 Reshape #1 before merge.

Before merge, remove the datagram buffer-clearing from `LengthDelimitedCodec::decode_eof` and leave that job to `UdpFramed`. Hoisting the duplicated reserve cap is optional.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | The shared codec now clears its caller's read buffer to fix a UDP-only problem | `tokio-util/src/codec/length_delimited.rs:622` |
| 2 | 🟡 DESIGN NOTE | The 64 KiB reserve cap is defined twice inside the same codec | `tokio-util/src/codec/length_delimited.rs:574` |

---

### 🟠 1 · The shared codec now clears its caller's read buffer to fix a UDP-only problem

`tokio-util/src/codec/length_delimited.rs:622` · *Principle:* **Fix the fault, not the symptom** — Steve McConnell (*Code Complete*), George Fairbanks (*Just Enough Software Architecture*).

`LengthDelimitedCodec` is a public codec used by every framer, not only `UdpFramed`. Its `decode_eof` now throws away whatever is left in a buffer that belongs to the caller. That rule makes sense for datagrams, but the codec now applies it to stream users too. The `Decoder` contract at `tokio-util/src/codec/decoder.rs:133` explicitly allows building frames "_across_ eof boundaries on sources that can be resumed". `FramedImpl` (`tokio-util/src/codec/framed_impl.rs:178-181`) is built to keep that buffer when the stream is resumed after EOF. With this change, any stream framer that resumes after EOF loses its leftover bytes, and the change is buried inside a codec rather than in the UDP framer that the description says it is for.

In `tokio-util/src/codec/length_delimited.rs:614-628`, the codec resets its own state, which only the codec can do. It also clears the caller's buffer:

```rust
Ok(None) => {
    self.state = DecodeState::Head;
    src.clear();                 // ← codec discards the caller-owned buffer
    Err(io::Error::other("bytes remaining on stream"))
}
```

The same diff already clears that buffer in the layer that knows where datagrams end. In `tokio-util/src/udp/frame.rs:87-90`:

```rust
Err(err) => {
    pin.is_readable = false;
    pin.rd.clear();              // ← UdpFramed already resets the buffer at each datagram boundary
    return Poll::Ready(Some(Err(err)));
}
```

> 🧭 **Alternative:** Delete `src.clear()` at `length_delimited.rs:622`. Keep `self.state = DecodeState::Head` there, because the `Decoder` trait has no reset hook and only the codec can reset its own state. `UdpFramed` keeps clearing the buffer at `frame.rs:85`/`frame.rs:89`. That way each layer owns its own piece: the codec owns its parse state and the framer owns the bytes. The UDP recovery test still covers datagrams, and the stream framers keep the buffer they own.

---

### 🟡 2 · The 64 KiB reserve cap is defined twice inside the same codec

`tokio-util/src/codec/length_delimited.rs:574` · *Principle:* **Don't repeat knowledge** — John Ousterhout (*A Philosophy of Software Design*), Dave Thomas & Andy Hunt (*The Pragmatic Programmer*).

The limit on how much the codec reserves per step is a decision that applies to the whole codec. Right now it exists as two separate local constants, so a later change to one leaves the other on the old value. This is cold code inside one module and easy to undo, so it doesn't block merge.

In `tokio-util/src/codec/length_delimited.rs:565` (`decode_head`) and again at `:574` (`decode_data`):

```rust
const MAX_STEP_RESERVE: usize = 64 * 1024;   // ← line 565, decode_head
...
const MAX_STEP_RESERVE: usize = 64 * 1024;   // ← line 574, decode_data: second copy
```

> 🧭 **Alternative:** Replace both with a single module-level `const` next to the other codec items. This follows the existing pattern in this crate, where buffer sizes are named once per module (`INITIAL_CAPACITY` at `tokio-util/src/codec/framed_impl.rs:25`, `INITIAL_RD_CAPACITY` at `tokio-util/src/udp/frame.rs:55`). You could also move the shared "reserve up to the cap" step into one small private helper that both decode paths call.