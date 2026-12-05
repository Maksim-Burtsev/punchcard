5 findings (1 🔴 Important, 1 🟣 Pre-existing, 3 🟡 Nit):

1. 🔴 Important `tokio-util/src/codec/length_delimited.rs:620`: A FramedRead over a reader that can continue after EOF now loses its frame alignment. When decode_eof hits a partial frame, the `Ok(None)` arm clears `src` and resets `self.state` to `Head`. Fix: do this reset only for datagram callers. Keep it in UdpFramed (clear `rd` there and reset the codec, or add an opt-in), or at least document that decode_eof drops partial frames.

   Failure scenario: FramedImpl lets a stream be polled again after EOF (the documented 'paused' state, e.g. a tailed file or a TTY after Ctrl-D). A frame with header `\x00\x00\x00\x0a` and payload 'ab' is buffered when the first EOF arrives. decode_eof returns 'bytes remaining on stream', clears the buffer and sets the state to Head. The reader then delivers the other 8 payload bytes, and they are read as a new length header. Before this change the state stayed Data(10) and the buffer was kept, so the frame was completed correctly.

2. 🟣 Pre-existing `tokio-util/src/codec/length_delimited.rs:626`: decode_eof's two failure paths handle the buffer differently. On `Err` it resets `state` but leaves the bad header bytes in `src`, while on `Ok(None)` it clears `src`. Fix: treat both paths the same way, either clearing `src` on `Err` too or clearing it in neither.

   Failure scenario: A FramedRead over a resumable reader gets an oversized header (> max_frame_len) at EOF, and decode_eof returns InvalidData. The reader resumes after the paused state. The same header is still at the front of the buffer, so every later poll returns the same error and the stream cannot recover.

3. 🟡 Nit `tokio-util/src/udp/frame.rs:163`: A datagram that fails to send is now dropped for good, whatever the error was. poll_flush clears `wr` and sets `flushed = true` before it checks `send_res`, so a retry after a transient error has nothing to send. Fix: drop the buffer only for errors that will clearly fail again (e.g. EMSGSIZE), or document that one failed flush drops the datagram.

   Failure scenario: On macOS/BSD a busy socket can make sendto fail with ENOBUFS. The error comes back from poll_send_to, `wr` is cleared and `flushed` is set to true. When the caller retries `send`/`flush`, it gets Ok without sending anything, so the frame is lost. Before this change the retry sent the frame again.

4. 🟡 Nit `tokio-util/tests/length_delimited.rs:896`: The test `header_only_caps_initial_buffer_reservation` relies on exact BytesMut/Vec allocation behaviour. It checks `buf.capacity() <= 64 * 1024` after `reserve(65536)` on a buffer that has advanced 4 bytes from capacity 4. That passes only because Vec grows to exactly off+65536 and then subtracts the offset. Fix: assert a looser bound (e.g. `< 1 MiB`, or well below the 8 MiB declared length).

   Failure scenario: Any change in how `bytes` or `alloc` grows or rounds capacity (e.g. rounding to a size class, or a different growth path for KIND_VEC with an offset) makes capacity 65540 or more. The test then fails even though the cap is working as intended.

5. 🟡 Nit `tokio-util/src/codec/length_delimited.rs:574`: `MAX_STEP_RESERVE` (64 KiB) is declared twice, once in decode_head and once in decode_data. If someone later changes one copy and not the other, the two functions disagree. Fix: move it to a single module-level const.

   Failure scenario: A future change raises the cap in decode_head only. decode_data then keeps growing the buffer in 64 KiB steps, and the cap no longer behaves the same way in both functions.