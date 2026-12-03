## 🟠 Ship after #1.

Fix #1 before merging: while the event loop runs, the new delegate refuses every termination request, which includes the ones sent at logout, restart and shutdown. #2 asks for the PR description and changelog to match what the code now does.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Logout, restart and shutdown are cancelled while any Slint loop is running | `internal/backends/winit/macos.rs:71` |
| 2 | 🔵 QUESTION | The final code intercepts every termination source, which the description says this PR leaves out | `internal/backends/winit/macos.rs:90` |

---

### 🔴 1 · Logout, restart and shutdown are cancelled while any Slint loop is running

`internal/backends/winit/macos.rs:71` · A macOS user who logs out, restarts or shuts down while a Slint app is in `run()` will see the logout aborted by that app.

The diff adds `applicationShouldTerminate:` to winit's delegate. While a loop is active, it queues `Exit` and returns `NSTerminateCancel` without checking why termination was requested:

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
                Ok(()) => TERMINATE_CANCEL,   // ← also the answer given to loginwindow during logout
                Err(_) => TERMINATE_NOW,
            }
        })
```

AppKit routes the system's quit Apple event, sent at logout, restart and shutdown, through `terminate:` and this delegate method. AppKit documents that returning `NSTerminateCancel` there cancels the whole logout, not only this app's exit. The Slint loop then returns and the process exits normally, but the session stays up and macOS reports that the app interrupted the logout. Before this change, the same request ended the process and the logout went ahead.

The commit message says "Logout, shutdown, and physical Dock interactions remain untested", and the 14 subprocess cases never send a logout-style quit. I could not run a logout here, so this card relies on AppKit's documented contract and not on a demonstration.

> 🔧 **Fix:** A termination request from the system (logout, restart, shutdown) must not be cancelled, though it should still let `run()` return and destructors run where AppKit allows. User-initiated Quit and Command-Q must keep returning from `run()` as the new tests require.

---

### 🔵 2 · The final code intercepts every termination source, which the description says this PR leaves out

`internal/backends/winit/macos.rs:90` · Release notes and maintainers would approve a narrower change than the one being merged.

The description presents a narrow change: it says it will "Replace the fallback with a regular menu item and route its activation through the existing `Exit(generation)` event", and that "Dock/system termination remains outside this PR". The last commit (`977a79f7`) dropped that design. It instead hooks the one AppKit method that every termination path goes through:

```rust
    // Winit 0.30 does not expose a replaceable application delegate.
    let selector = sel!(applicationShouldTerminate:);
    if let Some(class) = AnyClass::get(c"WinitApplicationDelegate")
        && class.instance_method(selector).is_none()
```

Three things follow, and the description and changelog line mention none of them:
- **Dock Quit and other apps' `terminate` calls:** both now end the Slint loop. The new `external` case even tests the `NSRunningApplication terminate` path.
- **Logout and shutdown:** these now reach the handler too (#1).
- **Apps with `role: quit`:** the description promises that "applications needing confirmation can provide a quit role". For Dock Quit and other external requests, though, the handler sends `Exit` directly and skips the app's quit callback, so that promise covers only the menu item and Command-Q.

> 🔧 **Fix:** Update the description and ChangeLog line to list all the termination sources that now return from `run()`, and either route them through the app's quit-role callback or state that Dock and system Quit skip it.
