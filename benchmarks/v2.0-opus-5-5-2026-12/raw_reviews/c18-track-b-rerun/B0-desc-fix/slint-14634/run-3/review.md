## 🟠 Ship after #1.

Finding #1 must be fixed before merge: while a Slint loop is running, the new delegate hook cancels every termination request, including macOS logout, restart and shutdown. #2 is a stale description to fix in the same PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Every termination request is cancelled, so a running Slint app can stop the user's logout, restart or shutdown | `internal/backends/winit/macos.rs:71` |
| 2 | 🔵 QUESTION | The description describes a mechanism and scope that the final code no longer has | `internal/backends/winit/macos.rs:91` |

---

### 🔴 1 · Every termination request is cancelled, so a running Slint app can stop the user's logout, restart or shutdown

`internal/backends/winit/macos.rs:71` · A macOS user who logs out, restarts or shuts down with a Slint app running has that action cancelled by the app.

The diff adds `applicationShouldTerminate:` to winit's delegate class. The body at `internal/backends/winit/macos.rs:71` returns cancel whenever a loop is active and the exit event could be queued. It never asks why termination was requested:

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
                Ok(()) => TERMINATE_CANCEL,   // ← Cmd-Q, Dock Quit, and logout/restart/shutdown all get NSTerminateCancel
                Err(_) => TERMINATE_NOW,
            }
        })
```

AppKit sends this same delegate call for the system's logout, restart and shutdown quit events. Apple documents that answering `NSTerminateCancel` there cancels the whole session action. So the app quits through the queued `Exit`, but the user's logout is aborted and has to be started again. Before this change, AppKit terminated the app and the logout went through. The branch decides "cancel" without the one piece of context that matters, which is who asked for termination and why. The new test confirms that a quit request from another process is also cancelled and rerouted (`external` mode, `tests/default_quit.rs:169`). No case covers a logout-reason quit. I did not execute a logout, so this rests on AppKit's documented contract and not on a run.

> 🔧 **Fix:** A system-initiated termination (logout, restart, shutdown) must never be refused. Cmd-Q, the menu Quit and `terminate:` must still return from `run()` with destructors running, as the 14 test modes check today.

---

### 🔵 2 · The description describes a mechanism and scope that the final code no longer has

`internal/backends/winit/macos.rs:91` · Anyone approving from the description signs off on a design that is not in this diff.

The description says the fallback Quit becomes "a regular menu item" routed through "muda's event handler". It also says "Dock/system termination remains outside this PR". Commit 977a79f7 replaced all of that. The default Quit stays muda's `PredefinedMenuItem::quit` (`muda.rs:841`), no muda handler is installed, and the hook is added to winit's delegate class at `internal/backends/winit/macos.rs:91`:

```rust
    if let Some(class) = AnyClass::get(c"WinitApplicationDelegate")
        && class.instance_method(selector).is_none()
```

That hook catches every `terminate:` path. This includes the Dock, other processes, and the system session events from #1, so system termination is now squarely in scope. Was the description simply not updated after the last commit, or is the narrower scope it describes still the intent?

> 🔧 **Fix:** The PR description and ChangeLog line should describe the delegate-based mechanism and the full set of termination sources it now intercepts.
