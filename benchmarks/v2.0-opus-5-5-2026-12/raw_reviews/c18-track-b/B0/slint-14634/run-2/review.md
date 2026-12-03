## 🟠 Ship after #1.

Finding #1 must be fixed before merge, because every Slint app that is running its event loop would now cancel the user's logout, restart or shutdown. #2 and #3 can be done in this PR or a follow-up.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | System logout, restart and shutdown are cancelled by any running Slint app | `internal/backends/winit/macos.rs:72` |
| 2 | 🟡 DESIGN | "Is a loop running" is tracked a second time, and the two copies drift apart | `internal/backends/winit/lib.rs:1005` |
| 3 | 🟡 DESIGN | The quit-flag lifecycle and the stale-generation path have no test | `internal/backends/winit/tests/default_quit.rs` |

---

### 🔴 1 · System logout, restart and shutdown are cancelled by any running Slint app

`internal/backends/winit/macos.rs:72` · A macOS user who logs out, restarts or shuts down while a Slint app is in `run()` has that action cancelled, and has to start it again.

The new `applicationShouldTerminate:` handler at `internal/backends/winit/macos.rs:72` does not check why termination was requested. While a loop is active, every request gets the same answer:

```rust
            let Some(backend) = slot.borrow().upgrade() else { return TERMINATE_NOW };
            if !backend.native_quit_active.get() {
                return TERMINATE_NOW;
            }
            let generation =
                backend.event_loop_generation.load(std::sync::atomic::Ordering::Relaxed);
            match backend
                .event_loop_proxy
                .send_event(crate::SlintEvent(crate::CustomEvent::Exit(generation)))
            {
                Ok(()) => TERMINATE_CANCEL, // ← logout, restart and shutdown land here too
                Err(_) => TERMINATE_NOW,
            }
```

loginwindow's quit request reaches this same delegate method. AppKit documents that answering `NSTerminateCancel` to it aborts the logout or shutdown. The handler then quietly leaves its own loop, and nothing ever answers the system's request again: there is no `NSTerminateLater` and no `replyToApplicationShouldTerminate:`.

The PR description says "Dock/system termination remains outside this PR" and that the default Quit becomes a regular menu item. The final commit does neither. `muda.rs` is untouched, and the injected delegate method now catches every `terminate:`, from the Dock and the system included. Its own message says "Logout, shutdown … remain untested." I could not run this: there is no GUI session here, and a cold build was out of scope. The claim rests on AppKit's documented contract.

> 🔧 **Fix:** system-initiated termination (logout, restart, shutdown) must still go through, with the app given the chance to return from `run()` first, not refused. A user's Quit or Cmd-Q must still return from `run()` and run destructors. Update the PR description to match the final mechanism and scope.

---

### 🟡 2 · "Is a loop running" is tracked a second time, and the two copies drift apart

`internal/backends/winit/lib.rs:1005` · If an app calls a nested `run_event_loop()` or `process_events()` and that call fails, Cmd-Q hard-kills the process again for the rest of the session, with no code after `run()` and no destructors. The PR exists to prevent exactly that.

`process_events` at `internal/backends/winit/lib.rs:1005` works out whether a loop is active from outside, based on what the pump returned:

```rust
        #[cfg(target_os = "macos")]
        self.shared_data.native_quit_active.set(true);
        let result = loop_state.pump_events(timeout);
        #[cfg(target_os = "macos")]
        self.shared_data
            .native_quit_active
            .set(matches!(&result, Ok((_, winit::platform::pump_events::PumpStatus::Continue))));
```

`EventLoopState` already holds that fact: it takes `not_running_event_loop` while a loop runs and keeps `pump_run_active` across pumps. Here is `pump_events` at `internal/backends/winit/event_loop.rs:362`:

```rust
        let not_running_loop_instance = self
            .shared_backend_data
            .not_running_event_loop
            .take()
            .ok_or_else(|| PlatformError::from("Nested event loops are not supported"))?;
```

A nested call from a callback builds a fresh `EventLoopState`, which fails at that `take()` without touching the outer loop. The new flag is still written unconditionally on that error path: to `false` at `lib.rs:990` for `run_event_loop`, and to `matches!(Err, …) == false` for `process_events`. The outer loop keeps running, the flag says "inactive", and the delegate answers `TERMINATE_NOW`.

> 🔧 **Fix:** a single owner should decide whether termination is intercepted, using the state that actually holds the running loop. A failed nested `run_event_loop` or `process_events` must leave interception in place for the outer loop. An idle app (no loop, or a pumped run that has ended) must still terminate on Quit.

---

### 🟡 3 · The quit-flag lifecycle and the stale-generation path have no test

`internal/backends/winit/lib.rs` and `macos.rs` change behaviour, and no case in `tests/default_quit.rs` reaches the following:

| Case | Input | Expected |
|---|---|---|
| A pumped run ends, then the app quits | `process_events` until `Break`, then `[NSApp terminate:nil]` | the process terminates (the flag was cleared on `Break`) |
| A nested loop fails inside a running loop | a callback calls `slint::run_event_loop()` and gets `Err`, then Cmd-Q | the outer `run()` returns and destructors run |
| A stale Quit is queued across runs | two `terminate:` calls in one run before it drains, then a second `run()` | the second run continues until its own `quit_event_loop()` |
| A system logout during `run()` | `applicationShouldTerminate:` with a logout quit reason | the logout is not refused |

The `restart` mode does not cover row three. Its direct `applicationShouldTerminate:` call happens while the flag is `false` (asserted `reply == 1`), so it never queues an `Exit`. The description's statement that it "reproduces the stale-event bug" describes the earlier menu-item design.

> 🔧 **Fix:** each row has a case that goes red if the corresponding production change is reverted. The existing 14 modes keep their current assertions.

---

Out of scope, but look at this: the macOS `default_quit` test only runs in full or scheduled CI. `ci.yaml:63` skips `test_workspace` on macOS for ordinary PRs, which is the existing policy for every winit test.
