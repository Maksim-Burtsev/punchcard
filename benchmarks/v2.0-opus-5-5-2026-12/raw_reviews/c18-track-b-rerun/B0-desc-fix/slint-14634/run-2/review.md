## 🟠 Ship after #1.

Fix #1 before merging. It changes what happens when the system quits a Slint app on macOS, for example at logout or shutdown, and the PR description says that path is out of scope. #2 can wait for a later change.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Answering every termination request with "cancel" now also cancels logout and shutdown | `internal/backends/winit/macos.rs:78` |
| 2 | 🟡 DESIGN | A second runtime patch on winit's private delegate class sits outside the upgrade TODO | `internal/backends/winit/macos.rs:89` |

---

### 🔴 1 · Answering every termination request with "cancel" now also cancels logout and shutdown

`internal/backends/winit/macos.rs:78` · Suppose a macOS user logs out, restarts or shuts down while a Slint app is running. That app now answers "cancel" to the system's quit request, and that answer aborts the logout. Before this change, `terminate:` ended the process and the logout went ahead.

The description says "Dock/system termination remains outside this PR" and describes a muda menu handler. The final commit (977a79f7) dropped that design and hooks `applicationShouldTerminate:` instead. Every termination request goes through that hook: the Quit menu, Command-Q, Dock Quit, `NSRunningApplication terminate`, logout and shutdown. While a loop is active, `should_terminate` at `internal/backends/winit/macos.rs:78` always answers with cancel:

```rust
            match backend
                .event_loop_proxy
                .send_event(crate::SlintEvent(crate::CustomEvent::Exit(generation)))
            {
                Ok(()) => TERMINATE_CANCEL,   // ← the same answer for Cmd-Q and for logout/shutdown
                Err(_) => TERMINATE_NOW,
            }
```

In AppKit's contract, `NSTerminateCancel` means "do not terminate". During a logout or shutdown, macOS treats that answer as the app refusing, and cancels the logout. AppKit has a separate answer for "I will finish cleaning up, then quit": `NSTerminateLater`, followed by `replyToApplicationShouldTerminate:`.

I did not run a real logout. This rests on AppKit's documented behaviour. The commit message itself says "Logout, shutdown, and physical Dock interactions remain untested." None of the 14 test cases sends a logout or shutdown request; the `external` case sends a plain `terminate`.

> 🔧 **Fix:** A system-initiated termination (logout, restart, shutdown) must never be cancelled. It should still reach the code after `run()` and the destructors. Command-Q and Dock Quit must keep returning from `run()` the way the 14 existing cases check. Also update the PR description so it matches the delegate design and the full set of termination paths it now covers.

---

### 🟡 2 · A second runtime patch on winit's private delegate class sits outside the upgrade TODO

`internal/backends/winit/macos.rs:89` · When winit is next upgraded, someone has to remove this second patch on winit's private class. Nothing points them to it. If the class is renamed, the patch turns into a silent no-op, and Quit goes back to bypassing cleanup with no error.

The new installer at `internal/backends/winit/macos.rs:89` is the second copy of the "find `WinitApplicationDelegate` by name, then `class_addMethod`" mechanism:

```rust
    // Winit 0.30 does not expose a replaceable application delegate.
    let selector = sel!(applicationShouldTerminate:);
    if let Some(class) = AnyClass::get(c"WinitApplicationDelegate")
        && class.instance_method(selector).is_none()
```

The first copy is in `disable_macos_automatic_shortcut_localization` at `internal/backends/winit/lib.rs:623`. It lives in a different file and carries the only migration note:

```rust
    // This is done at runtime because winit 0.30 doesn't allow replacing its delegate.
    // TODO: Replace with a proper delegate class when upgrading to the next winit version.
    #[cfg(target_os = "macos")]
    fn disable_macos_automatic_shortcut_localization() {
```

In both copies, a missing class makes the `if let` skip without a word. The only signal would be the macOS-only `default_quit` test, which uses `harness = false`.

> 🔧 **Fix:** Keep the knowledge of winit's private delegate class name, and the plan to replace it at the next winit upgrade, in one place that both injected methods go through. Both behaviours (no shortcut localization, Quit returning from `run()`) must keep working.

---

I traced this by reading the code only. Nothing was built or run, because the regression test needs a macOS GUI session.
