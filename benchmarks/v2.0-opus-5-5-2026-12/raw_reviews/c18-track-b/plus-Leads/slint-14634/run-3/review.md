## 🟠 Ship after #1.

#1 needs fixing before merge: as written, it looks like any running Slint app would cancel a macOS logout, restart or shutdown. #2 is a question about the PR description, which no longer matches the final commit. Answer it in the description; it doesn't block the merge.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Answering every termination request with "cancel" also cancels logout and shutdown | `internal/backends/winit/macos.rs:73` |
| 2 | 🔵 QUESTION | The description describes an implementation the final commit replaced | `internal/backends/winit/macos.rs:63` |

---

### 🔴 1 · Answering every termination request with "cancel" also cancels logout and shutdown

`internal/backends/winit/macos.rs:73` · A macOS user who logs out, restarts or shuts down while a Slint app is running gets that request stopped by the app. The Slint loop exits, but the logout itself does not go ahead.

The new `applicationShouldTerminate:` handler at `internal/backends/winit/macos.rs:73` decides the same way for every caller. Whenever a loop is marked active, it queues `Exit` and tells AppKit not to terminate:

```rust
            if !backend.native_quit_active.get() {
                return TERMINATE_NOW;
            }
            let generation =
                backend.event_loop_generation.load(std::sync::atomic::Ordering::Relaxed);
            match backend
                .event_loop_proxy
                .send_event(crate::SlintEvent(crate::CustomEvent::Exit(generation)))
            {
                Ok(()) => TERMINATE_CANCEL, // ← sent for Cmd-Q, the Dock menu, logout and shutdown alike
                Err(_) => TERMINATE_NOW,
            }
```

AppKit treats `NSTerminateCancel` from the delegate as a refusal. During a logout or power-off, that refusal ends the whole session request, and the user sees "the app interrupted logout". This handler is not limited to the menu item: it runs for every `terminate:`. The `external` test case reaches it through `NSRunningApplication terminate`, which is the same route the Dock and the system use. Before this change, the process simply died and logout carried on. The commit message says logout and shutdown were not tested, and I could not run them either.

The decision also covers the pumped-loop case. `internal/backends/winit/lib.rs:1009` leaves the flag set after any `Continue`:

```rust
        self.shared_data
            .native_quit_active
            .set(matches!(&result, Ok((_, winit::platform::pump_events::PumpStatus::Continue))));
```

So if an embedding app stops calling `process_events`, termination is cancelled with an `Exit` queued that nothing will ever read, and the app can no longer be quit from the Dock.

> 🔧 **Fix:** a termination request is never refused outright. AppKit should get its answer once the Slint loop has actually returned, so a logout or shutdown completes after cleanup. The six menu, Cmd-Q and restart cases in `default_quit` must keep passing.

---

### 🔵 2 · The description describes an implementation the final commit replaced

`internal/backends/winit/macos.rs:63` · Anyone deciding whether to merge from the description gets the wrong scope. The description says the change installs a muda menu handler and that "Dock/system termination remains outside this PR". After commit `977a79f7`, `muda.rs` is unchanged across the range, and the delegate method intercepts every termination source.

The injected method at `internal/backends/winit/macos.rs:63`:

```rust
    unsafe extern "C-unwind" fn should_terminate(
        _this: *mut AnyObject,
        _cmd: Sel,
        _app: *mut AnyObject,
    ) -> usize {
```

The description also says that explicit `MenuItem { role: quit; }` entries keep their callbacks, "including delayed or conditional exit". That holds for Cmd-Q and the menu item. A Quit from the Dock still goes through this delegate and sends an unconditional `Exit`, so the app's confirmation callback never runs. Is that the intended contract, or should a declared `quit` role also receive system termination requests?

> 🔧 **Fix:** the description states the real scope (all of `terminate:`, Dock and system included) and says what an app with a conditional `quit` role should expect when the Dock sends Quit.

---

How this review was done: I read the code but ran nothing, because the macOS AppKit paths cannot be driven from here. I ran the three review passes myself instead of handing them to separate agents.
