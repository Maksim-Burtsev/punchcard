## 🟠 Reshape #1 before merge.

Before this merges, make the event-loop state the only place that knows whether a run is active. Note #2 is optional cleanup. Also, the PR description does not match `HEAD`: it describes a muda menu-item handler and says Dock/system termination is out of scope. The final commit instead adds an `applicationShouldTerminate:` method to winit's app delegate, which handles every native terminate request. Please update the description before review.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | `native_quit_active` duplicates the run state that `EventLoopState` already tracks | `internal/backends/winit/lib.rs:481` |
| 2 | 🟡 DESIGN NOTE | A second copy of the code that adds methods to `WinitApplicationDelegate`, in another file | `internal/backends/winit/macos.rs:90` |

---

### 🟠 1 · `native_quit_active` duplicates the run state that `EventLoopState` already tracks

`internal/backends/winit/lib.rs:481` · *Principle:* **Give every fact one authoritative home** — Steve McConnell (*Code Complete*), Martin Kleppmann & Chris Riccomini (*Designing Data-Intensive Applications*).

The fact "a Slint run is active" now lives in two places, each with its own rules. Anyone who later changes how a pumped run starts or ends has to update both, or the terminate handler will act on a stale answer.

`EventLoopState` already owns this. It bumps the generation, sets `pump_run_active`, and clears it only on `Exit` (`internal/backends/winit/event_loop.rs:369-389`):

```rust
if !self.pump_run_active {
    self.pump_run_active = true;          // ← the existing home for "a pumped run is active"
    self.shared_backend_data.event_loop_generation.fetch_add(1, …);
}
…
if matches!(result, winit::platform::pump_events::PumpStatus::Exit(_)) {
    self.pump_run_active = false;
}
```

The diff adds a second flag in `Backend::process_events` and `Backend::run_event_loop` (`internal/backends/winit/lib.rs:1005-1011`). It decides from the outside whether the run is still active:

```rust
self.shared_data.native_quit_active.set(true);
let result = loop_state.pump_events(timeout);
self.shared_data
    .native_quit_active
    .set(matches!(&result, Ok((_, PumpStatus::Continue))));   // ← re-implements the rule above
```

> 🧭 **Alternative:** Keep a single "run active" `Cell<bool>` on `SharedBackendData`, since the delegate callback can only reach `SharedBackendData`. Write it only inside `EventLoopState::run` and `EventLoopState::pump_events`, next to the generation bump that already marks the start of a run. Replace `pump_run_active` with that cell, or derive one from the other. Then delete the six `#[cfg(target_os = "macos")]` set calls in `lib.rs`. Keep these behaviours: queued generation-tagged `Exit`, and cancelling termination while a pumped run sits between `process_events` calls.

---

### 🟡 2 · A second copy of the code that adds methods to `WinitApplicationDelegate`, in another file

`internal/backends/winit/macos.rs:90` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

This is now the second hand-written copy of the class lookup, the "skip if the method exists" check, `class_addMethod`, the `transmute` to `Imp` and the type-encoding string. Because the copies sit in two files, the winit upgrade has two sites to find and migrate, and only one of them is marked. Here is the new copy (`internal/backends/winit/macos.rs:90-104`):

```rust
// Winit 0.30 does not expose a replaceable application delegate.
let selector = sel!(applicationShouldTerminate:);
if let Some(class) = AnyClass::get(c"WinitApplicationDelegate")
    && class.instance_method(selector).is_none()
{
    unsafe { objc2::ffi::class_addMethod(…, c"Q@:@".as_ptr()); }
}
```

The existing copy is `SharedBackendData::disable_macos_automatic_shortcut_localization` (`internal/backends/winit/lib.rs:603-637`). Only that copy has the migration TODO:

```rust
// This is done at runtime because winit 0.30 doesn't allow replacing its delegate.
// TODO: Replace with a proper delegate class when upgrading to the next winit version.
…
if let Some(cls) = AnyClass::get(c"WinitApplicationDelegate")
    && cls.instance_method(sel).is_none()
```

> 🧭 **Alternative:** Put both delegate methods together in `macos.rs`, behind one helper such as `add_winit_delegate_method(sel, imp, types)`, with a single TODO for replacing the delegate. Call it from `SharedBackendData::new` (`lib.rs:545`), where `disable_macos_automatic_shortcut_localization()` is already called. Both methods would then move to a proper delegate class together.

---

Other checks on the shape of the change, none of which became a card:
- **Layer:** The change stays inside `internal/backends/winit`. The new exit path uses the existing `CustomEvent::Exit(generation)` handling in `event_loop.rs:178-191` instead of adding a new way to quit. No public API is added.
- **Global state:** `QUIT_BACKEND` is a `thread_local` holding a weak reference. That is justified because an Objective-C method added with `class_addMethod` has no way to receive user data.
- **Dependencies:** The new `objc2*` dependencies are macOS-only dev-dependencies.