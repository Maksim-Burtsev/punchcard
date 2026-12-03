## 🟠 Ship after #1.

Fix #1 before merging: as written, every running Slint app on macOS will block the user's logout, restart or shutdown. #2 and #3 don't block, but should be settled in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | The new delegate cancels system logout, restart and shutdown | `internal/backends/winit/macos.rs:73` |
| 2 | 🔵 QUESTION | The PR description describes a mechanism this branch no longer contains | `internal/backends/winit/macos.rs:90` |
| 3 | 🟡 DESIGN | The delegate-injection hack now exists in two places, and the upgrade TODO covers only one | `internal/backends/winit/macos.rs:89` |

---

### 🔴 1 · The new delegate cancels system logout, restart and shutdown

`internal/backends/winit/macos.rs:73` · Any macOS user who logs out, restarts or shuts down while a Slint event loop is running gets the logout aborted by the app.

The final commit stopped handling only the Quit menu item. It now answers `applicationShouldTerminate:` for every caller of `terminate:`, and that includes the system's logout, restart and shutdown requests. The handler at `internal/backends/winit/macos.rs:73` returns cancel whenever a loop is active:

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
                Ok(()) => TERMINATE_CANCEL,   // ← also the answer given to a logout or shutdown
                Err(_) => TERMINATE_NOW,
            }
```

AppKit's documented contract is that `NSTerminateCancel` vetoes the whole power-off or logout sequence, not just this app's exit. The process still leaves `run()` a moment later through the queued `Exit`, but the logout has already stopped, and the user sees a message that this app cancelled it. The PR description says "Dock/system termination remains outside this PR", and the commit message lists logout and shutdown as untested. The diff does change those paths, though: before this PR they terminated the process. The `external` test mode exercises the Apple-event quit path but only checks that `run()` returned, so it can't see the veto. I confirmed this by reading the code against AppKit's documentation, not by running a logout.

> 🔧 **Fix:** a system-initiated termination (logout, restart, shutdown) must never be refused by the delegate. The Quit menu item, Command-Q and the Dock's Quit must still return from `run()` so destructors run.

---

### 🔵 2 · The PR description describes a mechanism this branch no longer contains

`internal/backends/winit/macos.rs:90` · Anyone reading the PR or the squashed commit will look for code that isn't there.

The description says the change will "Replace the fallback with a regular menu item" and "Install muda's event handler for the default application menu". It also says the native menu callback captures the generation. The last commit (977a79f7) reverses all of that. It keeps muda's predefined Quit item, explicitly avoids "claiming muda's process-wide handler", and injects a delegate method:

```rust
    let selector = sel!(applicationShouldTerminate:);
```

The scope claims no longer hold either. Dock Quit, `NSRunningApplication.terminate` and system termination now go through this code, and pumped loops (`process_events`) gained new state. Is the description going to be rewritten for the delegate approach, with its new scope (finding #1) stated?

> 🔧 **Fix:** the PR description and ChangeLog line describe the delegate-based mechanism and the full set of termination sources it now intercepts.

---

### 🟡 3 · The delegate-injection hack now exists in two places, and the upgrade TODO covers only one

`internal/backends/winit/macos.rs:89` · The next winit upgrade will remove one injection and can easily miss the other.

The new code at `internal/backends/winit/macos.rs:89` copies the runtime class-patching pattern:

```rust
    // Winit 0.30 does not expose a replaceable application delegate.
    let selector = sel!(applicationShouldTerminate:);
    if let Some(class) = AnyClass::get(c"WinitApplicationDelegate")
        && class.instance_method(selector).is_none()
    {
```

The existing copy at `internal/backends/winit/lib.rs:622`, in a different file, is the one that carries the migration note ("TODO: Replace with a proper delegate class when upgrading to the next winit version"):

```rust
        let sel = sel!(applicationShouldAutomaticallyLocalizeKeyEquivalents:);
        if let Some(cls) = AnyClass::get(c"WinitApplicationDelegate")
            && cls.instance_method(sel).is_none()
        {
```

Both copies depend on winit's private class name `WinitApplicationDelegate`, and both silently do nothing if that name changes. The new copy goes further and keeps a thread-local `Weak` to backend state that the delegate reads. Following the house pattern was the right call. The issue is that the knowledge "Slint patches winit's delegate" now lives in two files, and only one of them says so.

> 🔧 **Fix:** keep all methods injected into winit's delegate in one place under the single upgrade TODO, so replacing the delegate on the next winit version moves both. Shortcut localization and Quit-returns-from-`run()` must both keep working.

---

Out of scope, but worth a look: the `default_quit` test needs the `muda` feature, so a direct `i-slint-backend-winit` user without muda (winit's own default menu) runs the new delegate path untested. The backend selector always enables muda, so normal Slint apps are covered.
