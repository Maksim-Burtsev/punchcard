## 🟠 Ship after #1.

Fix #1 before merge: as written, a Slint app that is running will veto a macOS logout, restart or shutdown. #2 is a smaller cleanup and can come in a later change.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Every system-initiated quit is cancelled, so a running Slint app aborts logout, restart and shutdown | `internal/backends/winit/macos.rs:72` |
| 2 | 🟡 DESIGN | A second hand-copied method injection into winit's private delegate class | `internal/backends/winit/macos.rs:90` |

---

### 🔴 1 · Every system-initiated quit is cancelled, so a running Slint app aborts logout, restart and shutdown

`internal/backends/winit/macos.rs:72` · A macOS user who logs out, restarts or shuts down while a Slint app is running gets the session-end request cancelled. They then have to retry it after the app has gone.

The description says Dock and system termination are out of scope. The head commit, though, no longer swaps the menu item. It injects `applicationShouldTerminate:` into winit's delegate, and AppKit asks that method before every `terminate:`, whoever sent it. That includes the loginwindow quit event sent at logout, restart and shutdown. While a loop is active, the injected `should_terminate` answers with a flat cancel:

```rust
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
    Ok(()) => TERMINATE_CANCEL,   // ← returned for Cmd-Q and for logout/shutdown alike
    Err(_) => TERMINATE_NOW,
}
```

AppKit's documented contract for `NSTerminateCancel` is that the termination does not happen, and a logout, restart or shutdown that asked for it is cancelled. Queuing `Exit` then ends `run()` and the process exits, but by then the session-end request has already been refused. The flag stays `true` between pumps after `PumpStatus::Continue` (`lib.rs:1009-1011`), so an app that embeds the loop through `process_events` refuses for as long as it stays alive. The commit message says logout and shutdown were not tested. The new test's `external` case only covers an `NSRunningApplication terminate` from another process, which nobody is waiting on. I did not run a logout. This card rests on AppKit's documented contract.

> 🔧 **Fix:** a termination the system starts (logout, restart, shutdown) must not be refused, and the process must still end on that request. Cmd-Q and the default Quit item must keep returning from `run()` and running destructors, as the existing cases prove.

---

### 🟡 2 · A second hand-copied method injection into winit's private delegate class

`internal/backends/winit/macos.rs:90` · Whoever upgrades winit next has two hidden `class_addMethod` patches to find and remove. Only one of them carries the TODO that points at them.

The house copy is in `disable_macos_automatic_shortcut_localization` at `internal/backends/winit/lib.rs:622`. It sits under the comment "TODO: Replace with a proper delegate class when upgrading to the next winit version":

```rust
let sel = sel!(applicationShouldAutomaticallyLocalizeKeyEquivalents:);
if let Some(cls) = AnyClass::get(c"WinitApplicationDelegate")
    && cls.instance_method(sel).is_none()
{
```

The diff repeats the same lookup by class name, the same guard and the same transmute-and-add in `install_termination_handler` at `internal/backends/winit/macos.rs:90`, in a different file and called from a different place (`build()` rather than `SharedBackendData::new`):

```rust
let selector = sel!(applicationShouldTerminate:);
if let Some(class) = AnyClass::get(c"WinitApplicationDelegate")
    && class.instance_method(selector).is_none()
{
```

If winit renames the class or starts implementing either selector itself, both patches quietly do nothing. Nothing ties the second one to the planned delegate replacement.

> 🔧 **Fix:** the knowledge of how Slint patches winit's delegate (class name, the guard against an existing method, and the upgrade TODO) lives in one place, and both injected selectors keep their current behavior.

---

Nothing was built or run for this review: the evidence comes from reading the code at `HEAD` and AppKit's documented `applicationShouldTerminate:` contract. Out of scope, but the PR description still describes the earlier muda-event-handler design ("Install muda's event handler for the default application menu…"). The head commit replaced that design, so update the description before merge.
