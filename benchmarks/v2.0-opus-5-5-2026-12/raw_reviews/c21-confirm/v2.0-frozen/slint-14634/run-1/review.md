## 🟠 Ship after #1.

Finding #1 must be fixed before merge, because every Slint app on macOS would block logout and shutdown while its event loop runs. #2, #3 and #4 can be fixed in this PR or later.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Every termination request is cancelled, including system logout and shutdown | `internal/backends/winit/macos.rs:71` |
| 2 | 🟡 DESIGN | `native_quit_active` is a separate copy of "a loop is running" and drifts from the real state | `internal/backends/winit/lib.rs:986` |
| 3 | 🟡 DESIGN | A second copy of the winit delegate injection, away from the one the upgrade TODO points to | `internal/backends/winit/macos.rs:89` |
| 4 | 🟡 DESIGN | The flag's exit and error transitions have no test | `internal/backends/winit/lib.rs` |

---

### 🔴 1 · Every termination request is cancelled, including system logout and shutdown

`internal/backends/winit/macos.rs:71` · A macOS user who logs out, restarts or shuts down while a Slint app is running will have that logout aborted by the app.

The new delegate method can't tell why it was asked to terminate. While a loop is active it always answers "cancel" and queues an `Exit` event:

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
                Ok(()) => TERMINATE_CANCEL,   // ← Cmd-Q, Dock, AppleScript quit, logout, shutdown alike
                Err(_) => TERMINATE_NOW,
            }
        })
```

AppKit sends the same `applicationShouldTerminate:` during the logout, restart and shutdown sequence. Answering cancel there aborts the whole sequence, and macOS shows the user that this app interrupted it. Slint's loop then returns, and the process may well exit, but the logout is already gone and the user has to start it again. Scripted and installer quits (`tell application … to quit`) are hit the same way: the sender gets a "user canceled" reply even though the app exits a moment later. That last point comes from AppKit's documented behavior; I couldn't run it, because winit and muda aren't in the offline cargo cache.

The PR description promises the opposite: "Dock/system termination remains outside this PR". It also still describes the earlier muda-menu-item approach that the final commit replaced, while the final commit's own message lists logout and shutdown as untested.

> 🔧 **Fix:** a system-initiated termination (logout, restart, shutdown) must never be answered with cancel. User-initiated Quit and Cmd-Q still return from `run()` with destructors run, and the description and ChangeLog should say which termination sources the change now covers.

---

### 🟡 2 · `native_quit_active` is a separate copy of "a loop is running" and drifts from the real state

`internal/backends/winit/lib.rs:986` · If a nested event-loop call fails, Cmd-Q goes back to exiting the process without cleanup for the rest of the session, which is exactly the bug this PR fixes.

The diff sets the flag by hand around `run()`, and the error path clears it too:

```rust
        #[cfg(target_os = "macos")]
        self.shared_data.native_quit_active.set(true);
        let result = loop_state.run();
        #[cfg(target_os = "macos")]
        self.shared_data.native_quit_active.set(false);   // ← also runs when *this* call failed but an outer loop is live
        let new_state = result?;
```

A `run_event_loop()` called from inside a callback fails immediately in `EventLoopState::run` at `internal/backends/winit/event_loop.rs:319`, because the outer loop already holds the winit loop:

```rust
        let not_running_loop_instance = self
            .shared_backend_data
            .not_running_event_loop
            .take()
            .ok_or_else(|| PlatformError::from("Nested event loops are not supported"))?;
```

That failed inner call sets the flag to false while the outer loop keeps running. From then on `should_terminate` returns `TERMINATE_NOW`. The opposite drift happens in `process_events` at `lib.rs:1009`: the flag stays true after a `Continue`. A host that stops pumping, such as Node's polling fallback when `quitEventLoop()` throws, therefore leaves every later `terminate:` cancelled, with nobody left to process the queued `Exit`. The backend already tracks whether a loop is live, through `not_running_event_loop` being taken and through `pump_run_active`.

> 🔧 **Fix:** derive "a Slint loop is live" from the state the event loop already keeps, so a failed nested call or an abandoned pump can't make it disagree. Today's run, pump and idle answers must stay as they are.

---

### 🟡 3 · A second copy of the winit delegate injection, away from the one the upgrade TODO points to

`internal/backends/winit/macos.rs:89` · Whoever upgrades winit will find one injection and miss the other, and the missed one stops working without any error.

The new injection in `install_termination_handler` is called from `BackendBuilder::build`:

```rust
    // Winit 0.30 does not expose a replaceable application delegate.
    let selector = sel!(applicationShouldTerminate:);
    if let Some(class) = AnyClass::get(c"WinitApplicationDelegate")   // ← silently skipped if the class is renamed
        && class.instance_method(selector).is_none()
```

The existing one, in `SharedBackendData::disable_macos_automatic_shortcut_localization` at `internal/backends/winit/lib.rs:608`, carries the only upgrade note:

```rust
    // TODO: Replace with a proper delegate class when upgrading to the next winit version.
    #[cfg(target_os = "macos")]
    fn disable_macos_automatic_shortcut_localization() {
```

Both copies repeat the class-name string, the `instance_method(...).is_none()` guard and the `class_addMethod`/`transmute` sequence. If the class name changes or winit implements the selector itself, both turn into no-ops without logging anything.

> 🔧 **Fix:** keep the knowledge of winit's delegate class in one place that both selectors go through, so the upgrade TODO covers both. Both selectors must still be installed after the event loop is built.

---

### 🟡 4 · The flag's exit and error transitions have no test

`internal/backends/winit/lib.rs` and `macos.rs` change, and no test in `tests/default_quit.rs` reaches these cases:

| Case | Input | Expected |
|---|---|---|
| flag cleared after a pumped run ends | `pump` mode, then call `applicationShouldTerminate:` after `process_events` returns `Break` | reply is `1` (terminate now), as `restart` already asserts after `run()` |
| a failed nested run leaves the outer loop's flag alone | `run_event_loop()` called from a callback in a running loop, then a native Quit | outer `run()` returns and `CLEANUP_DROPPED` is printed |
| native Quit during the very first pump | a Quit delivered in the first `process_events` call | the pump returns `Break` and cleanup runs |
| handler without muda | a macOS build without the `muda` feature, quit via `terminate:` | `run()` returns; the test is currently gated on `required-features = ["muda", …]` |

> 🔧 **Fix:** each row needs a mode that goes red when the matching flag transition is reverted, and the existing 14 modes must keep passing.

Out of scope, but worth a look: under `.github/workflows/ci.yaml:63`, the macOS job skips the workspace tests on PRs that touch only `internal/backends/winit/**`. So this regression test runs only in full or scheduled CI.

I couldn't build or run anything. winit and muda aren't in the offline cargo cache, so every finding above comes from reading the code, plus AppKit's documented behavior for #1.
