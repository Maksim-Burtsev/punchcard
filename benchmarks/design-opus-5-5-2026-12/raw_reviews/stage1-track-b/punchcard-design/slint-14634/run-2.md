I've finished reading the code and checking it against the constitution. Here is the review.

## 🟡 Right shape, notes #1…#2.

You can merge this design after cleaning up two small pieces of design debt. First, though, rewrite the PR description. It still describes the earlier muda menu-item approach. HEAD (977a79f7) instead adds `applicationShouldTerminate:` to winit's application delegate. That now covers Dock and system termination, which the description says are "outside this PR".

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN NOTE | `native_quit_active` is a second copy of "the loop is running", kept outside the event-loop state that already tracks it | `internal/backends/winit/lib.rs:481` |
| 2 | 🟡 DESIGN NOTE | Second copy of the "add a method to winit's delegate" mechanism, but it finds the class by its private name and does nothing silently if that fails | `internal/backends/winit/macos.rs:91` |

---

### 🟡 1 · `native_quit_active` is a second copy of "the loop is running", kept outside the event-loop state that already tracks it

`internal/backends/winit/lib.rs:481` · *Principle:* **Give every fact one authoritative home** — Steve McConnell (*Code Complete*), Martin Fowler (*Refactoring*).

`EventLoopState` already owns the run lifecycle. It bumps the generation and tracks `pump_run_active` for pumped loops. The new flag repeats that knowledge in a third place: two call sites in `Backend`, each with its own rule. Whoever next adds a run entry point or an early-return path has to keep all three in step, or native Quit will quietly start terminating the process or cancelling it.

`internal/backends/winit/lib.rs:1005-1011` works out "is a pumped run still active?" a second time:

```rust
        #[cfg(target_os = "macos")]
        self.shared_data.native_quit_active.set(true);
        let result = loop_state.pump_events(timeout);
        #[cfg(target_os = "macos")]
        self.shared_data
            .native_quit_active
            .set(matches!(&result, Ok((_, winit::platform::pump_events::PumpStatus::Continue))));  // ← mirrors pump_run_active
```

`internal/backends/winit/event_loop.rs:369-389` is where that fact already lives:

```rust
        if !self.pump_run_active {
            self.pump_run_active = true;
            // Like `run`, so that a quit requested before this run doesn't end it.
            self.shared_backend_data.event_loop_generation.fetch_add(1, ...);
        }
        ...
        if matches!(result, winit::platform::pump_events::PumpStatus::Exit(_)) {
            self.pump_run_active = false;   // ← the authoritative end of a pumped run
        }
```

> 🧭 **Alternative:** Make the generation bump and the flag one operation on `SharedBackendData`. For example, have `begin_run()` / `end_run()` called exactly where `run()` and `pump_events` already bump the generation and clear `pump_run_active`. Then delete the `#[cfg]` set/clear pairs in `run_event_loop` and `process_events`. In the same place, add a `request_exit()` helper that both `should_terminate` (`macos.rs:76-80`) and `Proxy::quit_event_loop` (`lib.rs:1037-1039`) call, instead of each loading the generation and sending `Exit` themselves. Behaviour must not change: Quit between pumps still queues an exit, and Quit after `run()` returns still terminates.

---

### 🟡 2 · Second copy of the "add a method to winit's delegate" mechanism, but it finds the class by its private name and does nothing silently if that fails

`internal/backends/winit/macos.rs:91` · *Principle:* **Conform to how this codebase already solves this class of problem** — John Ousterhout (*A Philosophy of Software Design*), George Fairbanks (*Just Enough Software Architecture*).

The repo already adds a method to winit's delegate in one place. That code gets the class from the live `NSApplication` delegate and logs a warning if the method already exists. The new copy instead looks up winit's internal class name as a string and does nothing at all on either miss. A winit upgrade that renames the class, or that implements `applicationShouldTerminate:` itself, would remove this fix with no diagnostic, and the core backend would be the code paying for it.

`internal/backends/winit/macos.rs:89-93`:

```rust
    // Winit 0.30 does not expose a replaceable application delegate.
    let selector = sel!(applicationShouldTerminate:);
    if let Some(class) = AnyClass::get(c"WinitApplicationDelegate")   // ← private winit class name
        && class.instance_method(selector).is_none()                   // ← silent no-op on collision
```

The existing pattern is at `tools/editor/open_documents.rs:63-81`:

```rust
    match application.delegate() {
        Some(delegate) => {
            let delegate: &AnyObject = delegate.as_ref();
            let class: *const AnyClass = delegate.class();   // ← class taken from the live delegate
            ...
            if !added.as_bool() {
                tracing::warn!("The application delegate already implements application:openURLs:");
```

> 🧭 **Alternative:** Use the same approach as the editor. Get the class from `NSApplication::sharedApplication(mtm).delegate()`, check what `class_addMethod` returns, and log a warning when the method can't be installed. Also keep the existing comment about winit 0.30 as the marker to remove this once winit has a delegate hook. The one-backend-per-thread `QUIT_BACKEND` thread-local already follows the house pattern (`OPEN_FILE`) and can stay.

---

Out of lens (verify with /punchcard): `macos.rs:82` returns `NSTerminateCancel`, not `NSTerminateLater` + `replyToApplicationShouldTerminate:`. That blocks logout or shutdown whenever the app keeps running after `run()` returns. The commit message says logout and shutdown were not tested.