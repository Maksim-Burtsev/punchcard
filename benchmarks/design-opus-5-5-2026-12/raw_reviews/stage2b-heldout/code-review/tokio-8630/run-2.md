6 findings (3 🔴 Important, 3 🟡 Nit):

1. 🔴 Important `tokio-util/src/codec/length_delimited.rs:620`: `LengthDelimitedCodec::decode_eof` now deletes the buffered partial frame and resets the state to `Head` when it errors on a truncated frame. `FramedRead`/`Framed` call `decode_eof` every time the reader returns 0 bytes, and `FramedImpl` is built to resume reading after an EOF or error. Fix: reset the state and clear the buffer in `UdpFramed` only, so the generic `decode_eof` keeps its partial-frame state.

   Failure scenario: A FramedRead over a resumable reader (a file being appended to, a TTY, or a pipe that briefly returns 0) holds a 4-byte header that declares 100 bytes plus 10 payload bytes. The reader returns 0, so decode_eof errors and now clears those 14 bytes. When the next 90 payload bytes arrive, they are read as a new length header, producing garbage lengths or a frame-too-large error. Before this change the stream resumed and produced the correct frame.

2. 🔴 Important `tokio-util/src/udp/frame.rs:165`: `UdpFramed::poll_flush` now silently drops the pending datagram on any `poll_send_to` error, including transient ones. Before, `wr` was kept and `flushed` stayed false, so a retry of flush/close resent the datagram. Fix: clear only on errors that cannot succeed later (such as EMSGSIZE), or document that a send error drops the frame.

   Failure scenario: A send hits a transient error such as ENOBUFS, or ECONNREFUSED left over from an earlier ICMP. The caller gets the error, the frame is already gone, and a retry of flush returns Ok(()) without sending anything, so the message is lost without notice.

3. 🔴 Important `tokio-util/src/codec/length_delimited.rs:551`: The new check `num_skip + n < head_len` returns InvalidData for frames that used to decode. It rejects every adjusted length that is shorter than the unskipped part of the header, not only the non-advancing case (`num_skip == 0 && n == 0`) that causes the spin. Fix: limit the check to the case that does not advance, or record the behavior change in the changelog/docs.

   Failure scenario: A codec configured with `num_skip(2)`, `length_field_offset(2)` and `length_field_length(2)` (head_len 4) receives a frame whose length is 1. It used to return a 1-byte frame and advance the buffer, but now fails the whole stream with InvalidData.

4. 🟡 Nit `tokio-util/src/codec/length_delimited.rs:573`: Large frames now grow the buffer through many capped `reserve(64 KiB)` calls (in `decode_head` and again on every `decode_data` call) instead of one exact allocation. That can mean repeated reallocations and copies of the partial frame as it grows. Fix: once a meaningful share of the frame has actually arrived, reserve the rest in one call; or benchmark large-frame throughput.

   Failure scenario: An 8 MiB frame arriving over a fast TCP stream used to be allocated once. Now the buffer is reallocated and memcpy'd several times as it doubles, and `reserve` runs on every poll, which slows throughput for large-frame workloads.

5. 🟡 Nit `tokio-util/src/codec/length_delimited.rs:572`: `const MAX_STEP_RESERVE: usize = 64 * 1024` is defined twice, once in `decode_head` and again in `decode_data`. If someone changes one copy, the two reserve paths will cap at different sizes. Fix: hoist it to a single module-level constant.

   Failure scenario: A later edit changes the cap in decode_head but not in decode_data, so the head and data reserve paths cap at different sizes without anyone noticing.

6. 🟡 Nit `tokio-util/tests/length_delimited.rs:896`: `header_only_caps_initial_buffer_reservation` asserts `capacity() <= 64 * 1024`. That only passes because of how BytesMut currently does its reserve arithmetic: the result is exactly 65536 here. Fix: assert a looser bound (for example, well below 8 MiB) so the test doesn't depend on BytesMut internals.

   Failure scenario: A bytes release that rounds capacity up (for example, to the allocator size class, or keeping the 4 advanced bytes) gives a capacity just over 65536, and the test fails even though nothing regressed.

No CLAUDE.md applies to the changed files, so there are no conventions findings.