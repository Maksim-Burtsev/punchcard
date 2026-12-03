## 🟠 Ship after #1.

Fix #1 before merging: while a Slint loop is running, every termination request gets "cancel", and that includes logout, restart and shutdown. #2 and #3 can follow in a later change.

I couldn't build or run anything for this review. The winit and muda sources aren't in the local cargo cache and there's no network access, so everything below comes from reading the code. The AppKit behaviour in #1 is the documented contract and was not reproduced here.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Logout, restart and shutdown are cancelled by any running Slint app | `internal/backends/winit/macos.rs:71` |
| 2 | 🟡 DESIGN | `native_quit_active` is a second copy of "a loop is running" that goes stale on a failed nested call | `internal/backends/winit/lib.rs:986` |
| 3 | 🟡 DESIGN | The native-termination paths that can regress have no test | `internal/backends/winit/macos.rs`, `lib.rs` |

---

### 🔴 1 · Logout, restart and shutdown are cancelled by any running Slint app

`internal/backends/winit/macos.rs:71` · On macOS, a user with a Slint app open who logs out, restarts or shuts down has that action aborted, and has to start it again after the app has already quit.

The injected `applicationShouldTerminate:` handler never asks why termination was requested. It answers `TERMINATE_CANCEL` whenever a loop is active:

```rust
        QUIT_BACKEND.with(|slot| {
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
                Ok(()) => TERMINATE_CANCEL,   // ← also the reply to loginwindow's quit during logout/shutdown
                Err(_) => TERMINATE_NOW,
            }
        })
```

AppKit routes every termination source through this one delegate method: the Quit menu, Cmd-Q, Dock Quit, AppleScript `quit`, and the quit event loginwindow sends for logout, restart and power-off. Replying `NSTerminateCancel` to loginwindow aborts the whole session action. The handler then quits anyway: the queued `Exit` ends the loop a moment later and `main` returns. The user is left logged in, without the app, and with a "cancelled logout" notice. Before this change, `terminate:` ran to completion and the logout went ahead.

The PR description says "Dock/system termination remains outside this PR", but the final commit's delegate hook now handles all of them. The description also still describes the muda `MenuEvent` approach that this commit replaced.

> 🔧 **Fix:** System and AppleEvent termination requests must not be refused. Defer the reply until the Slint loop has exited and then allow termination, rather than cancelling. Cmd-Q, the Quit menu and Dock Quit must still return from `run()` and run destructors.

---

### 🟡 2 · `native_quit_active` is a second copy of "a loop is running" that goes stale on a failed nested call

`internal/backends/winit/lib.rs:986` · If an app makes a nested `run_event_loop()` or `process_events()` call, that call fails, and from then on the outer loop answers Cmd-Q with an immediate `exit()`. Destructors and the code after `run()` are skipped again, which is the bug this PR set out to fix.

`run_event_loop` sets the new flag unconditionally on both sides of `loop_state.run()`:

```rust
        #[cfg(target_os = "macos")]
        self.shared_data.native_quit_active.set(true);
        let result = loop_state.run();
        #[cfg(target_os = "macos")]
        self.shared_data.native_quit_active.set(false);   // ← also runs when run() failed instantly as a nested call
        let new_state = result?;
```

When an outer loop is already running, `EventLoopState::run` at `internal/backends/winit/event_loop.rs:318` fails at once. The outer loop keeps running, but the flag now says no loop is active:

```rust
    pub fn run(mut self) -> Result<Self, corelib::platform::PlatformError> {
        let not_running_loop_instance = self
            .shared_backend_data
            .not_running_event_loop
            .take()
            .ok_or_else(|| PlatformError::from("Nested event loops are not supported"))?;
```

`process_events` has the same problem: it writes `false` for any `Err`. A panic unwinding out of either call skips the reset and leaves the flag stuck at `true`, so a later idle Quit is cancelled with nothing left to handle the `Exit`. The backend already tracks the same fact in `not_running_event_loop` and `pump_run_active`. This flag is a third copy that is set by hand and can disagree with the other two.

> 🔧 **Fix:** "A Slint loop will handle `Exit`" should come from the state the loop machinery already owns, or the flag should only change when a loop actually starts and stops. A failed nested call or an unwind must not change how the outer loop answers Quit. Idle Quit and between-pump Quit must keep their current replies.

---

### 🟡 3 · The native-termination paths that can regress have no test

`internal/backends/winit/macos.rs` and `internal/backends/winit/lib.rs` change, and no mode in `tests/default_quit.rs` reaches these cases:

| Case | Input | Expected |
|---|---|---|
| a failed nested loop doesn't clear the active state | a callback in `run()` calls `run_event_loop()` (which errors), then a native Quit | `run()` returns and the cleanup runs; the process is not killed |
| the flag is reset after a pumped loop ends | `process_events` until `Break`, then `[NSApp terminate:nil]` | the process terminates (the reply is NOW); today only `idle-quit` checks this, and only after `run()` |
| a stale native `Exit` from the native path is ignored | two `terminate:` calls in one run (Cmd-Q pressed twice), then a second `app.run()` | the second run continues until its own `quit_event_loop()`. `restart` doesn't test this, because it calls the delegate while idle and so no `Exit` is ever queued |
| `custom` actually reaches the delegate | the `role: quit` item | not applicable: this mode takes the muda callback path, which the diff doesn't touch, so it would stay green with the change reverted. Either drop it or label it as a check for unchanged behaviour |

PR CI skips the macOS workspace tests unless `qt` paths change (`.github/workflows/ci.yaml:63`), and on the other platforms `default_quit` compiles to an empty `main`. So the test runs only in the scheduled full CI, after merge.

> 🔧 **Fix:** Each row needs a mode that goes red when the guarded behaviour is reverted, and the existing 14 modes must keep passing. The test also has to run in a CI job that PRs touching `internal/backends/winit` actually trigger on macOS.
