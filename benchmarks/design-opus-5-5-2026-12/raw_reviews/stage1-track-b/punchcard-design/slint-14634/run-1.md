## 🟡 Right shape, notes #1…#2.

Mergeable as is. The approach is right: native termination is handled in the application delegate and goes through the existing `Exit(generation)` path, which covers every source of a Quit request without touching muda. Clean up the two notes below so the next winit upgrade and the next change to the event loop don't drift. Also update the PR description: it still describes the earlier muda-menu approach and says Dock/system termination is out of scope, which the final commit no longer matches.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN NOTE | Second winit-delegate injection placed in a module scheduled for deletion | `internal/backends/winit/macos.rs:59` |
| 2 | 🟡 DESIGN NOTE | `native_quit_active` mirrors loop-lifecycle state owned by `EventLoopState` | `internal/backends/winit/lib.rs:1006` |

---

### 🟡 1 · Second winit-delegate injection placed in a module scheduled for deletion

`internal/backends/winit/macos.rs:59` · *Principle:* **Treat duplicated knowledge as a defect on sight** — Steve McConnell (*Code Complete*), Martin Fowler (*Refactoring*).

This is the second time the backend patches a method into winit's `WinitApplicationDelegate` class at runtime. The new copy sits in a different file from the first, inside a module whose own header says to delete the whole file once wgpu is fixed. If someone later follows that instruction, they will silently remove the Quit fix. And whoever does the winit upgrade has to find two separate workarounds, in two files, that encode the same "winit 0.30 has no replaceable delegate" fact.

The module header at `internal/backends/winit/macos.rs:18-19` (kept by this diff) still says the whole file is temporary:

```rust
//! wgpu fixes this in <https://github.com/gfx-rs/wgpu/pull/10302>.
//! Remove this module once every wgpu version Slint builds against contains that fix.   // ← now also holds the Quit handler
```

The new injection is at `internal/backends/winit/macos.rs:89-95`:

```rust
    // Winit 0.30 does not expose a replaceable application delegate.
    let selector = sel!(applicationShouldTerminate:);
    if let Some(class) = AnyClass::get(c"WinitApplicationDelegate")
        && class.instance_method(selector).is_none()
    {
        unsafe {
            objc2::ffi::class_addMethod(
```

The existing sibling is at `internal/backends/winit/lib.rs:608-627`. It has the same lookup, guard and `class_addMethod`/`transmute` shape, plus the TODO that tracks its removal:

```rust
    // TODO: Replace with a proper delegate class when upgrading to the next winit version.   // ← only one copy is tracked here
    ...
        let sel = sel!(applicationShouldAutomaticallyLocalizeKeyEquivalents:);
        if let Some(cls) = AnyClass::get(c"WinitApplicationDelegate")
            && cls.instance_method(sel).is_none()
```

> 🧭 **Alternative:** Keep both delegate injections in one place, under the single TODO for the winit upgrade. One option is a small `add_winit_app_delegate_method(sel, imp, types)` helper that both `disable_macos_automatic_shortcut_localization` and `install_termination_handler` call. The other is a dedicated `macos/app_delegate.rs`, kept apart from the temporary wgpu reveal workaround. Then drop the added "application termination" line from the reveal module's header. Behavior must stay the same: an existing method is never overwritten, and neither the shortcut-localization override nor the termination hook is lost.

---

### 🟡 2 · `native_quit_active` mirrors loop-lifecycle state owned by `EventLoopState`

`internal/backends/winit/lib.rs:1006` · *Principle:* **Give every fact one authoritative home** — Steve McConnell (*Code Complete*), Brian Kernighan & Rob Pike (*The Practice of Programming*).

The new flag answers "is a Slint loop (or a pumped run) active?" `EventLoopState` already tracks that fact, through `pump_run_active` and the take/replace of `not_running_event_loop`. `Backend` now maintains a second copy from outside, toggling it around `run()` and `pump_events()` and working out pump status for itself. If the pump lifecycle in `event_loop.rs` changes later (when the generation is bumped, or how `exit_requested` maps to `Exit`), the flag the delegate reads will quietly disagree with the loop's real state.

The mirror is at `internal/backends/winit/lib.rs:1005-1011`:

```rust
        #[cfg(target_os = "macos")]
        self.shared_data.native_quit_active.set(true);
        let result = loop_state.pump_events(timeout);
        #[cfg(target_os = "macos")]
        self.shared_data
            .native_quit_active
            .set(matches!(&result, Ok((_, winit::platform::pump_events::PumpStatus::Continue))));   // ← re-derives pump_run_active
```

The authoritative version is at `internal/backends/winit/event_loop.rs:369-388`, right next to the generation bump that the delegate's `Exit(generation)` depends on:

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
            self.pump_run_active = false;
        }
```

> 🧭 **Alternative:** Give the fact one home that the delegate can read. Either move `pump_run_active` into `SharedBackendData` as a `Cell<bool>` and set it in `EventLoopState::run`/`pump_events`, or set the macOS flag inside those two methods, next to the generation bump and `pump_run_active`. Then delete the four `#[cfg(target_os = "macos")]` toggles in `lib.rs`. The behavior to keep: a Quit between pumps is still deferred to the pumped run, and with no loop running the delegate still returns `NSTerminateNow`.

Out of lens (verify with /punchcard): `should_terminate` at `internal/backends/winit/macos.rs:82` returns `NSTerminateCancel` for every termination request while a loop is active, so a system logout or shutdown is cancelled at the session level rather than deferred with `NSTerminateLater` / `replyToApplicationShouldTerminate:`.