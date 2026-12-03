## 🟠 Ship after #1.

Fix #1 before merge: while a Slint loop is running, the new delegate hook refuses every termination request, including logout, restart and shutdown. #2 and #3 can follow in this PR or a later one.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Logout, restart and shutdown are cancelled while a Slint loop runs | `internal/backends/winit/macos.rs:71` |
| 2 | 🟡 DESIGN | A second copy of the delegate-class injection sits away from its winit-upgrade TODO | `internal/backends/winit/macos.rs:89` |
| 3 | 🟡 DESIGN | The generation guard against stale native Quit is no longer tested | `internal/backends/winit/tests/default_quit.rs` |

---

### 🔴 1 · Logout, restart and shutdown are cancelled while a Slint loop runs

`internal/backends/winit/macos.rs:71` · Anyone logging out or shutting down a Mac while a Slint app is running has the logout cancelled by that app.

The last commit changed the approach. The description talks about a muda menu item, but the diff instead adds `applicationShouldTerminate:` to winit's `WinitApplicationDelegate`. That hook answers every `terminate:` the same way, without asking who sent it:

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
                Ok(()) => TERMINATE_CANCEL, // ← same reply for Cmd-Q, Dock Quit and loginwindow's logout quit
                Err(_) => TERMINATE_NOW,
            }
        })
```

The quit Apple event that loginwindow sends at logout, restart and shutdown arrives through this same `terminate:`. AppKit's documented meaning of `NSTerminateCancel` in that case is that the app refuses, so the whole logout is aborted. Nothing replies to AppKit later: the queued `Exit` only makes `run()` return, and by then the logout is already gone. This was traced from AppKit's documentation and winit 0.30.13's delegate, which defines only `applicationDidFinishLaunching:` and `applicationWillTerminate:`. It was not executed, and the commit message itself lists logout and shutdown as untested.

The PR description also still says "Dock/system termination remains outside this PR". Yet the test's `external` mode sends `NSRunningApplication terminate` and expects `run()` to return. The description and the ChangeLog line describe a change other than the one in the diff.

> 🔧 **Fix:** a system-initiated termination (logout, restart, shutdown) must still end the session after Slint's cleanup has run, rather than being refused. Cmd-Q, the menu Quit and Dock Quit must keep returning from `run()` with destructors run.

---

### 🟡 2 · A second copy of the delegate-class injection sits away from its winit-upgrade TODO

`internal/backends/winit/macos.rs:89` · Whoever upgrades winit will find one of the two injections. If the other silently stops installing, Cmd-Q goes back to skipping destructors.

The existing injection in `SharedBackendData` at `internal/backends/winit/lib.rs:608` carries the upgrade marker:

```rust
    // TODO: Replace with a proper delegate class when upgrading to the next winit version.
```

The new copy at `internal/backends/winit/macos.rs:89` depends on the same private winit class name, in a different file, with no marker:

```rust
    // Winit 0.30 does not expose a replaceable application delegate.
    let selector = sel!(applicationShouldTerminate:);
    if let Some(class) = AnyClass::get(c"WinitApplicationDelegate")
```

If winit renames or removes that class, `AnyClass::get` returns `None` and the hook is skipped without any log or error. Only the new subprocess test would notice. CI runs that test on macOS only in the scheduled full run, because `test_workspace` in `ci.yaml` skips macOS unless Qt paths change.

> 🔧 **Fix:** keep the knowledge that Slint patches winit's delegate class in one place covered by the upgrade TODO, so an upgrade has to deal with every patched selector. A missing class must be visible somewhere, not just do nothing.

---

### 🟡 3 · The generation guard against stale native Quit is no longer tested

`internal/backends/winit/tests/default_quit.rs` changes, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| Stale native Quit from a previous run | two `terminate:` calls in one `run()`, so the second `Exit(g)` is still queued; then a second `app.run()` | the second run keeps running until its own `quit_event_loop()` |
| Quit between pumps, then a switch to `run()` | `sendAction:` Quit after a `process_events` returned `Continue`, then `run_event_loop()` | the Quit is either honored or the process terminates; it must not be lost silently |
| Termination after a pumped loop has exited | `terminate:` after `process_events` returned `Break` | the process terminates, as `idle-quit` checks after `run()` |

The description says the restart case reproduces the stale-event bug. In the final test, though, `restart` calls `applicationShouldTerminate:` while the flag is false, so no `Exit` is ever queued and the generation check is never reached.

> 🔧 **Fix:** each row has a test that goes red when its guard is removed, and the existing 14 modes keep passing.

---

Nothing was built or run. All three findings come from reading the code, the winit 0.30.13 and muda 0.21.2 sources, and AppKit's documentation. The scratch worktrees have been removed, and your repository's worktree list is as it was.
