## 🟠 Reshape #1 before merge. Fold the new "loop is running" flag into the state that already tracks it, then merge.

One thing to know first: the PR description is out of date. It describes routing a muda menu item through `Exit(generation)`. The final commit `977a79f7` takes that approach out of `muda.rs` and instead answers `applicationShouldTerminate:` on winit's delegate. I reviewed the code at `HEAD`. The description should be updated to match it.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | `native_quit_active` copies run-state that `EventLoopState` already tracks | `internal/backends/winit/lib.rs:481` |
| 2 | 🟡 DESIGN NOTE | A second copy of the winit-delegate method injection now lives in another file | `internal/backends/winit/macos.rs:91` |

---

### 🟠 1 · `native_quit_active` copies run-state that `EventLoopState` already tracks

`internal/backends/winit/lib.rs:481` · *Principle:* **Give every fact one authoritative home** — Steve McConnell (*Code Complete*), Martin Fowler (*Refactoring*).

The question "is a Slint run active, including between pumps?" now has two answers that must stay in sync. That matters because the macOS termination handler uses this flag to choose between cancelling termination and letting the process die.

`EventLoopState` already owns the pumped-run lifecycle at `internal/backends/winit/event_loop.rs:72-74`:

```rust
    /// Set from the first `pump_events` of a run until it returns `PumpStatus::Exit`.
    pump_run_active: bool,   // ← authoritative; set/cleared at event_loop.rs:369-389
```

The diff adds a separate flag to `SharedBackendData` (`lib.rs:481`). In `process_events` (`lib.rs:1006-1011`) it works out the same rule a second time from the returned status, outside the code that owns it:

```rust
        self.shared_data.native_quit_active.set(true);
        let result = loop_state.pump_events(timeout);
        self.shared_data
            .native_quit_active
            .set(matches!(&result, Ok((_, winit::platform::pump_events::PumpStatus::Continue))));  // ← restates event_loop.rs:387-389
```

If the pump-exit rules in `event_loop.rs` change later (for example, how `exit_requested` becomes `Exit`), nothing forces `lib.rs` to change with them. The macOS handler at `macos.rs:73` would then make its cancel-or-terminate decision from a stale copy.

> 🧭 **Alternative:** Delete `native_quit_active` and the code in `run_event_loop`/`process_events` that sets it. Move the "loop active" fact into one `Cell<bool>` on `SharedBackendData`. Only `EventLoopState::run` (around `run_app_on_demand`) and `EventLoopState::pump_events` should write it, next to where `pump_run_active` is set and cleared today. `pump_run_active` then becomes that cell. `macos.rs` reads it unchanged, and the generation bump stays where it is.

---

### 🟡 2 · A second copy of the winit-delegate method injection now lives in another file

`internal/backends/winit/macos.rs:91` · *Principle:* **Treat duplicated knowledge as a defect** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

The workaround of adding methods to winit's private class at runtime now exists twice, in two modules, called from two different setup paths. Whoever upgrades winit has to find and remove both. Only one of them carries the removal note.

The existing copy is at `internal/backends/winit/lib.rs:614-630`, called from `SharedBackendData::new` (`lib.rs:545`):

```rust
    // TODO: Replace with a proper delegate class when upgrading to the next winit version.   // ← lib.rs:608
        if let Some(cls) = AnyClass::get(c"WinitApplicationDelegate")
            && cls.instance_method(sel).is_none()
        {
            unsafe { objc2::ffi::class_addMethod(/* … */, c"B@:@".as_ptr()); }
```

The new copy is at `internal/backends/winit/macos.rs:90-105`, called from `Backend::build` (`lib.rs:430`):

```rust
    // Winit 0.30 does not expose a replaceable application delegate.
    if let Some(class) = AnyClass::get(c"WinitApplicationDelegate")   // ← same private class name, same guard
        && class.instance_method(selector).is_none()
    {
        unsafe { objc2::ffi::class_addMethod(/* … */, c"Q@:@".as_ptr()); }
```

The commit message says it follows the existing pattern, and with only two copies this is debt, not a blocker.

> 🧭 **Alternative:** Move `disable_macos_automatic_shortcut_localization` into `macos.rs` next to `install_termination_handler`. Have both go through one small `add_winit_delegate_method(sel, imp, types)` helper that holds the `WinitApplicationDelegate` name and the single TODO. Both selectors keep their current behaviour. The future winit-upgrade change then touches one function that defines a delegate class.