6 findings (2 🔴 Important, 1 🟣 Pre-existing, 3 🟡 Nit):

1. 🔴 Important `tokio-util/src/codec/length_delimited.rs:620`: On a truncated frame, `decode_eof` now throws away the buffered payload and resets the state to `Head`. A resumable `FramedRead` (a file being appended to, a TTY after Ctrl-D, any `AsyncRead` that returns more data after reading 0 bytes) can no longer finish the frame. The rest of the payload is read as a new length header and the stream gets out of sync. Fix: do the reset and clear in `UdpFramed` only (it already clears `rd`), or add a datagram-specific path, so the generic `decode_eof` keeps `Data(n)` and the partial bytes as it did before.

   Failure scenario: Use `FramedRead::new(resumable_reader, LengthDelimitedCodec::new())`. The reader returns `\x00\x00\x00\x0aab`, then 0 bytes (EOF), and `decode_eof` errors and clears `src`. The reader then returns `cdefghij\x00\x00\x00\x01z`. `cdef` is read as a length of about 1.6 GB and the next frame fails with a frame-too-large error or garbage, where before it decoded `abcdefghij` correctly.

2. 🔴 Important `tokio-util/src/codec/length_delimited.rs:551`: The new non-advancing check also rejects frames that do advance. Any header where `num_skip + n < head_len` now fails with `InvalidData`, but the only real spin is when `num_skip == 0 && n == 0`, because nothing is consumed. With `num_skip(0)` and `0 < n < head_len`, or with `0 < num_skip < head_len`, decoding used to make progress and now returns a hard error. Fix: narrow the guard to `num_skip.saturating_add(n) == 0`. If the wider rejection is intended, document it as a behavior change.

   Failure scenario: Use a codec with `length_field_offset(2)`, `length_field_length(2)` and `num_skip(1)` (head_len 4). A header with a declared length of 0 used to advance 1 byte and decode. It now returns `InvalidData`, and `FramedRead` ends the stream on input that decoded before this change.

3. 🟣 Pre-existing `tokio-util/src/codec/length_delimited.rs:626`: The `Err` branch of `decode_eof` resets the state but does not clear `src`, unlike the new `Ok(None)` branch. That reset does nothing, because `decode_head` only errors while the state is already `Head`. The bad header stays in the buffer, so a resumed `FramedRead` fails again on the same bytes. Fix: clear or skip the bad header in the error path for consistency, or remove the no-op reset.

   Failure scenario: At EOF the buffer holds a header declaring more than `max_frame_len`. `decode_eof` returns `InvalidData` and leaves the header in `src`. If the reader resumes, the next poll hits the same header and returns the same error, and the codec cannot recover.

4. 🟡 Nit `tokio-util/src/udp/frame.rs:163`: `poll_flush` now clears `wr` and sets `flushed = true` before it checks the send result. Any `poll_send_to` error drops the datagram, including transient ones such as ENOBUFS or EAGAIN-like errors that macOS UDP sockets often return, and callers can no longer retry. Fix: drop the buffer only for errors that cannot succeed on retry (for example EMSGSIZE), or document that a failed `send` drops the item.

   Failure scenario: On macOS under heavy UDP load, `send_to` returns ENOBUFS. `framed.send(item)` returns an error and the item is lost. Calling `flush()` again does not resend it, where before the retry would have sent it.

5. 🟡 Nit `tokio-util/src/codec/length_delimited.rs:1092`: The overflow panic is now a silent hang. With `saturating_add` in `num_head_bytes` and `get_num_skip`, a huge `length_field_offset` gives `head_len == usize::MAX`. `decode` then always returns `None` and `FramedRead` buffers input without limit. Fix: validate `length_field_offset + length_field_len` in the builder and panic or error at configuration time instead of saturating.

   Failure scenario: Build with `.length_field_offset(usize::MAX - 1)`. Before, this panicked right away (in debug builds). Now the codec never produces a frame and the read buffer grows with every byte received, until memory runs out.

6. 🟡 Nit `tokio-util/src/codec/length_delimited.rs:566`: `const MAX_STEP_RESERVE: usize = 64 * 1024;` is defined twice, in `decode_head` and in `decode_data`, together with the same reserve-capping logic. If someone later changes one copy and not the other, the two caps will differ. Fix: hoist it to one module-level constant, or a helper such as `reserve_capped(src, n)`.

   Failure scenario: A maintainer raises the cap in `decode_head` only. The capacity growth during the data phase then no longer matches the header phase, with no compile error to flag it.