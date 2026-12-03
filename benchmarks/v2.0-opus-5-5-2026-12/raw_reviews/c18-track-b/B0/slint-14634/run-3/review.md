## 🟠 Ship after #1.

Finding #1 must be fixed before merge. #2 and #3 should be settled in this PR but don't block it. #4 lists tests to add.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Logout, restart and shutdown are now cancelled by any running Slint app | `internal/backends/winit/macos.rs:71` |
| 2 | 🟡 DESIGN | "A loop is running" is tracked twice, and the new copy can get stuck refusing Quit | `internal/backends/winit/lib.rs:1005` |
| 3 | 🔵 QUESTION | The description and ChangeLog describe a different mechanism and a narrower scope than the code | `internal/backends/winit/macos.rs:89` |
| 4 | 🟡 DESIGN | The delegate's termination paths have no test | `internal/backends/winit/tests/default_quit.rs` |

---

### 🔴 1 · Logout, restart and shutdown are now cancelled by any running Slint app

`internal/backends/winit/macos.rs:71` · A macOS user who logs out, restarts or shuts down while a Slint app is running has that request aborted by the app.

The new `applicationShouldTerminate:` method is added to the process-wide `WinitApplicationDelegate`. Every `terminate:` therefore reaches it, not only the Quit menu item and Command-Q. That includes Dock Quit, Apple Event quit and the system's logout, restart and shutdown. While a loop is active the method always replies cancel:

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
                Ok(()) => TERMINATE_CANCEL,   // ← also returned during a system logout or shutdown
                Err(_) => TERMINATE_NOW,
            }
        })
```

When an app returns `NSTerminateCancel` during a logout or shutdown, AppKit aborts the logout and macOS reports that this app cancelled it. The queued `Exit` still ends `run()` afterwards, but the user has to log out again. If the application keeps running after `run()` returns, logout is blocked every time. Before this change the delegate had no such method, so AppKit terminated immediately and the logout went ahead. The commit message says logout and shutdown are untested, and the PR description says system termination is out of scope.

> 🔧 **Fix:** System-initiated termination (logout, restart, shutdown) must never be cancelled: it may wait for the Slint loop to exit, but it must then let the termination continue. Menu Quit and Command-Q must still return from `run()` and run destructors.

---

### 🟡 2 · "A loop is running" is tracked twice, and the new copy can get stuck refusing Quit

`internal/backends/winit/lib.rs:1005` · An app that drives Slint through `process_events` and then stops pumping can no longer be quit from the menu, the Dock or Command-Q.

The diff adds `native_quit_active` and sets it by hand around each loop entry. In `process_events` it stays true after every `Continue`:

```rust
        #[cfg(target_os = "macos")]
        self.shared_data.native_quit_active.set(true);
        let result = loop_state.pump_events(timeout);
        #[cfg(target_os = "macos")]
        self.shared_data
            .native_quit_active
            .set(matches!(&result, Ok((_, winit::platform::pump_events::PumpStatus::Continue))));   // ← stays true between pumps
```

`EventLoopState` already tracks the same fact with its own rules, in `internal/backends/winit/event_loop.rs:369`:

```rust
        if !self.pump_run_active {
            self.pump_run_active = true;
```

Suppose a host pumps for a splash screen and never calls `process_events` again. Each Quit is then cancelled, and the `Exit` it queues is never processed, so the app can't be quit at all. In `run_event_loop` (`lib.rs:986-990`) the flag is reset only after `loop_state.run()` returns. If a callback panics and the panic is caught outside, the flag stays true and leaves the app in the same state. Any future loop entry point also has to remember this flag. If one forgets it, Quit silently falls back to a hard terminate.

> 🔧 **Fix:** One owner decides whether a loop can still process a queued `Exit`. The delegate cancels termination only when that owner says so. A panic, or a host that stops pumping, must not leave Quit refused.

---

### 🔵 3 · The description and ChangeLog describe a different mechanism and a narrower scope than the code

`internal/backends/winit/macos.rs:89` · Reviewers and the ChangeLog are told about a muda menu handler limited to Quit and Command-Q, but the PR ships a delegate hook that covers every kind of termination.

The description says the predefined Quit is replaced by "a regular menu item" routed through muda's event handler. It also says "Dock/system termination remains outside this PR". The head commit keeps `PredefinedMenuItem::quit` (`muda.rs` is unchanged) and instead installs a process-wide delegate method:

```rust
    // Winit 0.30 does not expose a replaceable application delegate.
    let selector = sel!(applicationShouldTerminate:);
```

The description also says Quit requests queued between runs are ignored by the generation check. The new `idle-quit` case asserts the opposite: an idle Quit terminates the process without running destructors (`tests/default_quit.rs:272-277`). Is the delegate hook the intended final design? If so, the description, the ChangeLog line and the scope statement should describe it, including the Dock and logout behavior in #1.

> 🔧 **Fix:** The PR description, ChangeLog and validation list describe the delegate-based mechanism and the terminations it now intercepts.

---

### 🟡 4 · The delegate's termination paths have no test

The `internal/backends/winit/macos.rs` and `internal/backends/winit/lib.rs` changes add these paths, and no test reaches them:

| Case | Input | Expected |
|---|---|---|
| Stale `Exit` from a native Quit across runs | Quit while a loop is active, then the loop ends some other way before `Exit` is handled (e.g. `quit_event_loop()` in the same tick), then `run()` again | The second run continues until its own timer fires |
| Pumped loop that ended with `Break` | `process_events` returns `Break`, then `applicationShouldTerminate:` is called | The reply is terminate-now (1) |
| Backend dropped | Drop the `Backend`/`SharedBackendData`, then call `applicationShouldTerminate:` | The reply is terminate-now (1) |
| Host stops pumping (#2) | Pump once with `Continue`, stop pumping, send Quit | Whatever #2 decides, pinned (today the Quit is cancelled and never handled) |

The commit `977a79f7` replaced the `restart` case's real queued Quit with a direct delegate call that queues nothing. Since then no test leaves a stale `Exit(generation)` in the queue, and the first row covers that gap.

> 🔧 **Fix:** Each row has a test that fails when the matching branch is removed, and the existing 14 Quit modes keep passing.

---

Out of scope, but worth a look: on macOS, CI runs the workspace tests only for full runs or when the `qt` filter matches. A PR that touches only `internal/backends/winit` therefore never runs `default_quit` on macOS, and on Linux and Windows its `main` is empty.

The three review passes worked by reading the code. Nothing was built and no tests were run, so the AppKit logout behavior in #1 rests on documented `NSTerminateCancel` behavior, not a run.
