## 🟠 Reshape #1…#3 before merge.

Before merging, rewrite the PR description so it covers the termination policy the code actually ships, then keep the "is a loop active" fact in one place and keep both runtime patches to winit's app delegate in one spot.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Process-wide termination policy shipped under a description that says it is out of scope | `internal/backends/winit/macos.rs:82` |
| 2 | 🟡 DESIGN NOTE | `native_quit_active` mirrors loop-activity state that `EventLoopState` already owns | `internal/backends/winit/lib.rs:1009` |
| 3 | 🟡 DESIGN NOTE | Second hand-copied `WinitApplicationDelegate` injection, away from the first | `internal/backends/winit/macos.rs:91` |

---

### 🟠 1 · Process-wide termination policy shipped under a description that says it is out of scope

`internal/backends/winit/macos.rs:82` · *Principle:* **State what a structural change gives up, where the reason stays readable** — George Fairbanks (*Just Enough Software Architecture*), Mark Richards & Neal Ford (*Fundamentals of Software Architecture*).

The description proposes swapping the fallback Quit for a regular muda menu item and says "Dock/system termination remains outside this PR". The code at HEAD does something else. It adds `applicationShouldTerminate:` to winit's delegate class, which affects the whole process. While a loop is running, every `terminate:` request is cancelled and turned into a non-vetoable `Exit`, whatever its source: the menu, the Dock, logout or shutdown, or another process. Every Slint app on macOS pays for this. Its response to system termination changes, the app gets no hook or opt-out, and the stated rationale describes a design that is no longer in the code.

`internal/backends/winit/macos.rs:78`:

```rust
            match backend
                .event_loop_proxy
                .send_event(crate::SlintEvent(crate::CustomEvent::Exit(generation)))
            {
                Ok(()) => TERMINATE_CANCEL,   // ← cancels *every* terminate: while a loop is active
                Err(_) => TERMINATE_NOW,
            }
```

The PR's own test confirms the wider scope: `internal/backends/winit/tests/default_quit.rs:71` sends `terminate` from a separate process and expects the cancel-and-exit path. Commit 977a79f7 says that logout and shutdown remain untested and that close-requested behaviour is "pending a maintainer decision".

> 🧭 **Alternative:** The delegate hook is a better seam than patching one menu item, so keep it. Before merge:
> - Rewrite the description and ChangeLog line to describe the delegate mechanism and its full scope: all `terminate:` senders, cancel-then-return-from-`run()`, and no app veto.
> - Get the pending maintainer decision on the logout/shutdown and close-requested trade-off.
> - Write that decision into the `macos.rs` module doc, next to the winit-upgrade TODO, so the rationale outlives the PR thread.

---

### 🟡 2 · `native_quit_active` mirrors loop-activity state that `EventLoopState` already owns

`internal/backends/winit/lib.rs:1009` · *Principle:* **Give every fact one authoritative home** — Steve McConnell (*Code Complete*), Martin Fowler (*Refactoring*).

"A Slint run is logically active, including between pumps" is now written in two places. `lib.rs` derives the new flag again from the pump result, while `event_loop.rs` already keeps `pump_run_active` next to the generation bump. If one of them changes, say a new exit path in `pump_events`, the other silently drifts, and the delegate then either cancels a termination no loop will act on or lets the process die mid-run.

`internal/backends/winit/lib.rs:1009`:

```rust
        self.shared_data
            .native_quit_active
            .set(matches!(&result, Ok((_, winit::platform::pump_events::PumpStatus::Continue))));  // ← re-derives pump activity
```

The authoritative copy already exists at `internal/backends/winit/event_loop.rs:369`:

```rust
        if !self.pump_run_active {
            self.pump_run_active = true;
            // Like `run`, so that a quit requested before this run doesn't end it.
            self.shared_backend_data
                .event_loop_generation
                .fetch_add(1, std::sync::atomic::Ordering::Relaxed);
        }
        ...
        if matches!(result, winit::platform::pump_events::PumpStatus::Exit(_)) {
            self.pump_run_active = false;   // ← same fact, other file
        }
```

> 🧭 **Alternative:** Move `pump_run_active` into `SharedBackendData` as one `Cell<bool>` that both the delegate and the generation logic read. Write it only inside `EventLoopState::run` and `pump_events`, beside the generation bump. Then delete `native_quit_active` and the four `#[cfg(target_os = "macos")]` setters in `run_event_loop` and `process_events`.

---

### 🟡 3 · Second hand-copied `WinitApplicationDelegate` injection, away from the first

`internal/backends/winit/macos.rs:91` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

The private class name and the `class_addMethod` + `transmute` code now appear twice, in two files, set up from two places: `SharedBackendData::new` at `lib.rs:545` and `Backend::build` at `lib.rs:430`. The winit-upgrade TODO points at only one of them. Whoever later replaces the runtime patching with a proper delegate will find one copy and miss the other, and the leftover copy would silently do nothing.

`internal/backends/winit/macos.rs:91`:

```rust
    if let Some(class) = AnyClass::get(c"WinitApplicationDelegate")   // ← private winit class name, copy #2
        && class.instance_method(selector).is_none()
    {
        unsafe {
            objc2::ffi::class_addMethod(
```

The existing copy is at `internal/backends/winit/lib.rs:607`:

```rust
    // TODO: Replace with a proper delegate class when upgrading to the next winit version.
    #[cfg(target_os = "macos")]
    fn disable_macos_automatic_shortcut_localization() {
        ...
        if let Some(cls) = AnyClass::get(c"WinitApplicationDelegate")   // ← copy #1
            && cls.instance_method(sel).is_none()
```

> 🧭 **Alternative:** Move `disable_macos_automatic_shortcut_localization` into `macos.rs` next to `install_termination_handler`. Put both behind one helper, for example `add_winit_delegate_method(sel, imp, types)`, that owns the class name and the safety reasoning. Move the TODO there too, so the winit upgrade has a single site to change.