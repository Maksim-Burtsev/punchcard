Checked the change against AppKit's `applicationShouldTerminate:` contract and the existing delegate-injection code; writing up the review now.

## 🟠 Ship after #1.

Finding #1 must be fixed before merge: while a Slint loop is running, the new delegate refuses every macOS termination request, logout and shutdown included. #2 can follow in a later change, and #3 needs the author to answer.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | System logout and shutdown are refused by every running Slint app | `internal/backends/winit/macos.rs:71` |
| 2 | 🟡 DESIGN | A second copy of the winit delegate-injection workaround | `internal/backends/winit/macos.rs:89` |
| 3 | 🔵 QUESTION | The PR description describes a design the code no longer uses | `internal/backends/winit/macos.rs:59` |

---

### 🔴 1 · System logout and shutdown are refused by every running Slint app

`internal/backends/winit/macos.rs:71` · While a Slint loop is active, every termination request now gets "cancel". That includes requests from the system as well as from the Quit menu. Users who log out, restart or shut down with a Slint app open would have that request refused.

The injected `applicationShouldTerminate:` does not check who sent the request. If a Slint loop is running, it queues `Exit` and refuses termination:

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
                Ok(()) => TERMINATE_CANCEL,   // ← AppKit, and whoever asked it, is told "no"
                Err(_) => TERMINATE_NOW,
            }
        })
```

AppKit's own header defines that reply as a refusal. The header points delegates that want to finish work before quitting to the deferred reply instead (`NSApplication.h:403`):

```objc
 @c NSTerminateCancel - the application should not be terminated
 @c NSTerminateLater - it may be ok to proceed with termination later.  The application must call `-replyToApplicationShouldTerminate:` with @c YES or @c NO once the answer is known
```

Before this change, the delegate had no such method, so AppKit used the default reply and allowed termination. Now the app tells loginwindow "no" even though it is about to exit. A refusal during logout or shutdown is how an app aborts that logout or shutdown. The PR description says "Dock/system termination remains outside this PR", and the commit message says "Logout, shutdown … remain untested". The code does not leave those paths alone, though: it intercepts every one of them. I confirmed the reply semantics from the SDK header but could not run a real logout here.

> 🔧 **Fix:** AppKit (and loginwindow behind it) must be told the app is terminating, not that it refused. Command-Q, the Quit menu and `NSRunningApplication.terminate` must still reach the code after `run()` and run stack destructors.

---

### 🟡 2 · A second copy of the winit delegate-injection workaround

`internal/backends/winit/macos.rs:89` · Moving off winit 0.30 now means finding and rewriting two separate runtime patches of `WinitApplicationDelegate`, in two files. Only one of them carries the migration TODO.

The new handler adds a method to winit's private delegate class at runtime:

```rust
    // Winit 0.30 does not expose a replaceable application delegate.
    let selector = sel!(applicationShouldTerminate:);
    if let Some(class) = AnyClass::get(c"WinitApplicationDelegate")
        && class.instance_method(selector).is_none()
    {
        unsafe {
            objc2::ffi::class_addMethod(
```

The same look-up, check and `class_addMethod` with a transmuted `Imp` already exists in `disable_macos_automatic_shortcut_localization` at `internal/backends/winit/lib.rs:608`. That copy is the one that holds the upgrade note:

```rust
    // TODO: Replace with a proper delegate class when upgrading to the next winit version.
    #[cfg(target_os = "macos")]
    fn disable_macos_automatic_shortcut_localization() {
        use objc2::runtime::{AnyClass, AnyObject, Bool, Imp, Sel};
        use objc2::sel;
```

The change follows the house pattern, which is right. But the knowledge "which delegate methods Slint patches into winit" is now spread across two files, and the TODO only covers one of them. The thread-local `QUIT_BACKEND` slot also depends on this patch. If winit or another crate ever defines `applicationShouldTerminate:` first, the `is_none()` guard skips the patch silently and the fix stops working without any error.

> 🔧 **Fix:** Keep all of Slint's additions to winit's application delegate in one place that the winit-upgrade TODO covers. If the termination hook can't be installed, report it instead of skipping it silently.

---

### 🔵 3 · The PR description describes a design the code no longer uses

`internal/backends/winit/macos.rs:59` · Reviewers and the ChangeLog are working from a description of the earlier muda-menu approach, not the delegate hook that actually ships.

The description says it replaces the fallback Quit with a regular menu item and installs "muda's event handler for the default application menu". It also says this works "without changing the event-loop implementation" and keeps Dock and system termination out of scope. The final commit (`977a79f7`) undoes all of that. It keeps muda's predefined Quit item, adds `install_termination_handler`, and sets the new `native_quit_active` flag around the calls in `run_event_loop` and `process_events` (`internal/backends/winit/lib.rs:986`, `:1006`). It also intercepts every termination source. Is the description going to be rewritten for the delegate design? In particular, the scope statement about Dock and system termination should match what #1 decides.

> 🔧 **Fix:** The PR description and ChangeLog line should describe the delegate-based mechanism and its actual scope (which termination sources it intercepts) before merge.
