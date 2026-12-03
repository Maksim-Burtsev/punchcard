## 🟠 Ship after #1.

Finding #1 needs fixing before merge, because the new delegate hook cancels logout, restart and shutdown while a Slint loop is running. #2 and #3 can be closed in this PR or soon after.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | The delegate cancels every termination request it receives, including logout, restart and shutdown | `internal/backends/winit/macos.rs:78` |
| 2 | 🟡 DESIGN | A rejected nested `run_event_loop` turns native Quit off for the rest of the outer loop | `internal/backends/winit/lib.rs:987` |
| 3 | 🟡 DESIGN | The new termination paths have uncovered cases, and the test doesn't run on PR CI | `internal/backends/winit/tests/default_quit.rs` |

---

### 🔴 1 · The delegate cancels every termination request it receives, including logout, restart and shutdown

`internal/backends/winit/macos.rs:78` · A macOS user who logs out, restarts or shuts down while a Slint app's loop is running will find that the app called it off.

The last commit hooks `applicationShouldTerminate:`, the single point every termination request passes through. That includes the Quit menu and Cmd-Q, but also Dock Quit, AppleScript `quit`, and the quit Apple Event that loginwindow sends at logout, restart and shutdown. Whenever a loop is active it answers "cancel". The handler body at `internal/backends/winit/macos.rs:78`:

```rust
            match backend
                .event_loop_proxy
                .send_event(crate::SlintEvent(crate::CustomEvent::Exit(generation)))
            {
                Ok(()) => TERMINATE_CANCEL,   // ← tells AppKit "don't quit", for every caller
                Err(_) => TERMINATE_NOW,
            }
```

AppKit documents that returning `NSTerminateCancel` while the system is logging out or shutting down aborts that whole sequence. A scripted `quit` also gets back a user-cancelled error, even though the app exits moments later through the queued `Exit`.

I couldn't run a logout here, so this rests on AppKit's documented contract. The 14 test modes don't cover it: `external` only checks that `NSRunningApplication terminate` was sent.

The PR description says "Dock/system termination remains outside this PR", but the final commit's hook catches exactly those requests. So both the description and the reply sent to the system say the opposite of what the app actually does.

> 🔧 **Fix:** When the app accepts a termination request, it must tell AppKit it is quitting, not that it refused. Logout, restart and shutdown must go ahead, and a scripted quit must get a success reply. Cmd-Q and the Quit menu must still return from `run()` and run destructors.

---

### 🟡 2 · A rejected nested `run_event_loop` turns native Quit off for the rest of the outer loop

`internal/backends/winit/lib.rs:987` · If an app calls `run()` or `run_event_loop()` from inside a callback, Cmd-Q then kills the process outright again for the rest of the outer run.

The flag that should mean "a loop is running" is set and cleared by bare statements around the call, at `internal/backends/winit/lib.rs:987`:

```rust
        self.shared_data.native_quit_active.set(true);
        let result = loop_state.run();
        #[cfg(target_os = "macos")]
        self.shared_data.native_quit_active.set(false);   // ← runs even when `run` never started a loop
```

A nested call fails right away inside `EventLoopState::run`, at `internal/backends/winit/event_loop.rs:319`:

```rust
        let not_running_loop_instance = self
            .shared_backend_data
            .not_running_event_loop
            .take()
            .ok_or_else(|| PlatformError::from("Nested event loops are not supported"))?;
```

When it does, the outer loop is still running but the flag is now `false`. `should_terminate` then returns `TERMINATE_NOW`, which is the old behaviour of exiting without unwinding. `process_events` called during `run()` takes the same path through its `Err` arm.

Calling `dialog.run()` from a callback is a common mistake, and each time it happens it silently undoes this fix for the rest of the outer run.

> 🔧 **Fix:** The flag must change only when this call actually started or ended a loop. A failed nested call must leave the outer loop's value as it was, and a normal `run()` or a pump returning `Break` must still clear it.

---

### 🟡 3 · The new termination paths have uncovered cases, and the test doesn't run on PR CI

The uncovered cases are in `internal/backends/winit/lib.rs` and `internal/backends/winit/macos.rs`. On macOS, `default_quit` runs only in full CI: `test_workspace` is false on macOS unless `qt` paths change, and the PR workflow passes `full: false`. A regression would therefore pass PR CI and only show up in the scheduled full runs.

| Case | Input | Expected |
|---|---|---|
| A stale Quit across restarts | A native Quit delivered in the same callback that calls `quit_event_loop()`, then a second `run()` | The second run continues until its own quit. Today `restart` calls `applicationShouldTerminate:` while idle, so no `Exit` is ever queued; contrary to the description, it no longer reproduces the stale-event case. |
| A nested loop that gets rejected | A callback calls `run_event_loop()` (which errors), then Cmd-Q | The outer `run()` returns and `CLEANUP_DROPPED` is printed |
| Terminate after a pumped loop ends | `process_events` returns `Break`, then `applicationShouldTerminate:` | Reply is `NSTerminateNow` (1) |

> 🔧 **Fix:** Each row needs a test that fails with the change reverted, and the macOS Quit test must run in PR CI for winit-backend changes.

---

Out of scope, but worth a look: the `Exit` handler still skips `close_requested` and leaves visible windows on screen while code after `run_event_loop()` runs. The commit message defers the close-requested part to a maintainer decision.

---

Nothing was built or run. Slint's build is too long for this check and no network was available, and the winit sources weren't on disk, so every claim comes from reading the code. AppKit's logout behaviour in #1 comes from Apple's documentation, not from a run.
