## 🟠 Ship after #1.

Fix #1 before merge: as written, every Slint app on macOS that is inside `run()` will refuse a system logout, restart or shutdown. #2 only asks for the PR description to be brought up to date.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Cancelling every termination also cancels system logout, restart and shutdown | `internal/backends/winit/macos.rs:71` |
| 2 | 🔵 QUESTION | The PR description describes the design this branch replaced | `internal/backends/winit/macos.rs:88` |

---

### 🔴 1 · Cancelling every termination also cancels system logout, restart and shutdown

`internal/backends/winit/macos.rs:71` · A macOS user who logs out, restarts or shuts down while a Slint app is running gets the system's "cancelled by <app>" prompt, and has to try again.

The new `applicationShouldTerminate:` handler can't tell a Command-Q from a logout or shutdown. While a loop is active it always answers "cancel":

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
                Ok(()) => TERMINATE_CANCEL,   // ← returned for the Quit menu and for logout/shutdown alike
                Err(_) => TERMINATE_NOW,
            }
        })
```

macOS delivers logout, restart and shutdown through this same delegate method. According to AppKit's documentation, an app that answers `NSTerminateCancel` aborts the whole session-ending sequence. In this design the app exits a moment later, once `run()` returns, but by then the logout has already been aborted.

The run-mode flag stays set for the entire `run()` call, and for pumped loops it stays set between `process_events` calls (`internal/backends/winit/lib.rs:1010`). That means the window where this happens is the app's whole normal lifetime, not some rare edge case. The final commit message says logout and shutdown are untested. I didn't run them either: this conclusion comes from AppKit's documented contract, not from an experiment.

> 🔧 **Fix:** a system-initiated logout, restart or shutdown must never be cancelled by the backend. A user Quit (menu, Command-Q, Dock, `NSRunningApplication.terminate`) must still return from `run()` and run destructors.

---

### 🔵 2 · The PR description describes the design this branch replaced

`internal/backends/winit/macos.rs:88` · Maintainers reading the description will review a different mechanism from the one that will actually merge.

The description says the change replaces the fallback with a regular menu item, installs muda's event handler for the default menu, and adds no production dependencies. It also says six Quit cases were validated. The last commit (`977a79f7`) undid all of that. It keeps muda's predefined Quit item and avoids muda's process-wide handler. Instead it injects a delegate method into winit's class at runtime and stores the backend in a thread-local:

```rust
    QUIT_BACKEND.with(|slot| *slot.borrow_mut() = backend);
    // Winit 0.30 does not expose a replaceable application delegate.
    let selector = sel!(applicationShouldTerminate:);
```

The new approach is the better one, and it follows the same class-injection pattern as `disable_macos_automatic_shortcut_localization` in `lib.rs`. But the trade-offs reviewers need to weigh are not mentioned in the description. Those are: the external-termination path is now covered (Dock, `NSRunningApplication.terminate`), the cancel semantics in #1, and the behaviour between pumps.

> 🔧 **Fix:** the description matches the final design: the delegate hook, the cancel/now policy, the pump-between behaviour and the 14-case test matrix. The ChangeLog line stays as it is.

---

I didn't need to set up any scratch worktrees or run any tests for this review; everything above comes from reading the diff and the surrounding code.
