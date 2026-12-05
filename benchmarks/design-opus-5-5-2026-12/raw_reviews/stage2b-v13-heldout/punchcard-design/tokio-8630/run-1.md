## 🟠 Reshape #1 before merge.

Decide who owns datagram discard after a decode error (the codec or `UdpFramed`), and put that rule in one place. Fold in the 🟡 note while you're in there.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Datagram-discard recovery is split between the codec and `UdpFramed` | `tokio-util/src/codec/length_delimited.rs:620` |
| 2 | 🟡 DESIGN NOTE | Per-step reserve cap is defined twice | `tokio-util/src/codec/length_delimited.rs:574` |

---

### 🟠 1 · Datagram-discard recovery is split between the codec and `UdpFramed`

`tokio-util/src/codec/length_delimited.rs:620` · The codec used by every `FramedRead` stream now clears its caller's buffer and resets its state to handle a UDP problem. `UdpFramed` also clears the same buffer on `Err`, against its own documented contract. Two layers now own one rule, and they don't agree.

*Principle:* **Report failure where it is detected, decide policy where the context is**: John Ousterhout (*A Philosophy of Software Design*), Rebecca Wirfs-Brock & Alan McKean (*Object Design*).

<details>
<summary>Evidence</summary>

`UdpFramed`'s doc comment, unchanged since the base commit, says the decoder owns cleanup. This is at `tokio-util/src/udp/frame.rs:27`:

```rust
/// `Ok(None)`. If a decoder wants to discard a malformed datagram and continue
/// receiving later datagrams, it should consume or clear the remaining bytes   // ← decoder's job
/// from the buffer before returning `Err`.
```

`UdpFramed::poll_next` now also clears the buffer on `Err` itself, at `tokio-util/src/udp/frame.rs:87`:

```rust
Err(err) => {
    pin.is_readable = false;
    pin.rd.clear();                    // ← transport now owns cleanup too
    return Poll::Ready(Some(Err(err)));
}
```

`LengthDelimitedCodec::decode_eof` handles this in two different ways, at `tokio-util/src/codec/length_delimited.rs:620`:

```rust
Ok(None) => {
    self.state = DecodeState::Head;
    src.clear();                       // ← codec clears caller's buffer here…
    Err(io::Error::other("bytes remaining on stream"))
}
Err(err) => {
    self.state = DecodeState::Head;    // ← …but not here
    Err(err)
}
```

`decode_eof` is shared by stream transports through `FramedRead` (`codec/framed_impl.rs:189`). Those transports can resume after an error (the errored → paused path), so datagram-discard behavior now applies to them as well. Only this codec resets its state. `LinesCodec` and `AnyDelimiterCodec` also override `decode_eof` and keep state across calls (for example `next_index` and `is_discarding` in `lines_codec.rs:21,29`), and they get nothing.

</details>

> 🧭 **Alternative:** Pick one owner. One option: `UdpFramed` owns the buffer discard (it already does at `frame.rs:87`), and you update the doc at `frame.rs:25-29` to say so. The codec then only resets its own `state`, the same way in both error branches, and drops `src.clear()`. The other option: keep the decoder-owns-cleanup contract and remove the `rd.clear()` on `Err` from `UdpFramed`. Either way, the contract and the code have to say the same thing.

---

### 🟡 2 · Per-step reserve cap is defined twice

`tokio-util/src/codec/length_delimited.rs:574` · `decode_head` and `decode_data` each define their own `MAX_STEP_RESERVE = 64 * 1024`. If someone tunes one and not the other, the head path and the data path will grow the buffer at different rates.

*Principle:* **Treat duplicated knowledge as a defect on sight**: John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

<details>
<summary>Evidence</summary>

The same constant and the same reserve expression appear in two neighboring functions (`length_delimited.rs:565-567` and `574-576`):

```rust
const MAX_STEP_RESERVE: usize = 64 * 1024;          // ← copy 1 (decode_head)
let needed = n.saturating_sub(src.len());
src.reserve(cmp::min(needed, MAX_STEP_RESERVE));
...
const MAX_STEP_RESERVE: usize = 64 * 1024;          // ← copy 2 (decode_data)
let needed = n - src.len();
src.reserve(cmp::min(needed, MAX_STEP_RESERVE));
```

This only affects internal code in one file, so it's easy to undo later.

</details>

> 🧭 **Alternative:** Move the constant to module level and use one small `reserve_step(n, src)` helper from both places. Keep the 64 KiB cap behavior as it is.