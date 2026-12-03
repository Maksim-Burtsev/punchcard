## 🟠 Ship after #1.

Finding #1 must be fixed before merge: while any Slint loop is running, the new hook refuses every termination request, and that includes macOS logout, restart and shutdown. #2 is a question about the PR description, and #3 lists tests that can be added in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Logout, restart and shutdown are cancelled while a Slint loop runs | `internal/backends/winit/macos.rs:71` |
| 2 | 🔵 QUESTION | The description covers a menu-item fix, but the code takes over every termination path | `internal/backends/winit/macos.rs:90` |
| 3 | 🟡 DESIGN | The new termination branches have no test for their fall-through paths | `internal/backends/winit/macos.rs` |

---

### 🔴 1 · Logout, restart and shutdown are cancelled while a Slint loop runs

`internal/backends/winit/macos.rs:71` · Any macOS user who logs out, restarts or shuts down with a Slint app open has that action cancelled, even though the app then quits anyway.

AppKit calls `applicationShouldTerminate:` for every termination request. That covers the Quit menu, Cmd-Q, the Dock, `NSRunningApplication terminate`, and the quit Apple Event that loginwindow sends at logout, restart and shutdown. While a loop is active, the injected handler gives the same answer to all of them:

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
                Ok(()) => TERMINATE_CANCEL,   // ← tells AppKit "do not terminate" ...
                Err(_) => TERMINATE_NOW,
            }
        })
```

The flag that leads to `TERMINATE_CANCEL` is true for the whole of every `run()`, as set in `run_event_loop` at `internal/backends/winit/lib.rs:986`:

```rust
        #[cfg(target_os = "macos")]
        self.shared_data.native_quit_active.set(true);
        let result = loop_state.run();   // ← ... while Exit makes this return and the process exits anyway
```

Under AppKit's documented contract, answering Cancel during a system logout or power-off aborts that whole session action. Here the system is told "refused" while the app goes on to exit, so the user sees the logout interrupted and has to start it again. Nothing in the diff tells a user Quit apart from a system-initiated one. The commit message lists logout and shutdown as untested, and none of the 14 test modes sends a quit Apple Event that carries a logout or shutdown reason.

> 🔧 **Fix:** A system logout, restart or shutdown must never be refused. Either let it proceed, or defer the reply and then answer it once the loop has returned. Cmd-Q and the Quit menu must still return from `run()` with destructors run. Add a test that drives the logout case.

---

### 🔵 2 · The description covers a menu-item fix, but the code takes over every termination path

`internal/backends/winit/macos.rs:90` · Reviewers and the changelog are told this fixes "the default macOS Quit menu and Command-Q", but the final commit changes every way the app can be asked to terminate.

The description talks about replacing the fallback with a regular menu item and installing muda's event handler. The final commit does neither. Instead it hooks the delegate selector that every termination request goes through:

```rust
    // Winit 0.30 does not expose a replaceable application delegate.
    let selector = sel!(applicationShouldTerminate:);
```

So Dock quit, `NSRunningApplication terminate` and the system's quit Apple Event now go through the same path, which is where #1 comes from. The description also says Dock and system termination are left out of this PR, which no longer matches the code. Is taking over all termination paths the intended scope? If so, the description and the ChangeLog line should say so; if not, the hook should be narrowed.

> 🔧 **Fix:** The PR description and ChangeLog describe the delegate-based mechanism and every termination path it now intercepts.

---

### 🟡 3 · The new termination branches have no test for their fall-through paths

`internal/backends/winit/macos.rs` and `internal/backends/winit/lib.rs` change, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| Pumped loop has exited | `process_events` until it returns `Break`, then `applicationShouldTerminate:` | the reply is Terminate Now (the flag was cleared after `PumpStatus::Exit`) |
| Exit event cannot be queued | flag active but `send_event` fails because the event loop is gone | the reply is Terminate Now, never Cancel with nobody left to act on it |

> 🔧 **Fix:** Each row has a mode in `default_quit.rs` that goes red when the branch is reverted, and the existing 14 modes keep passing.

---

Out of scope, but worth knowing: `.github/workflows/ci.yaml:63` runs the workspace tests on macOS PRs only when Qt paths change. That means `default_quit`, the only guard for this behaviour, won't run in PR CI for a change like this one.
