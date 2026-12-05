## 🟡 Right shape, notes #1.

You can merge this once note #1 is addressed or deliberately accepted. Also update the PR description first. It still describes the earlier muda menu-item approach, but the code at `HEAD` handles `applicationShouldTerminate:` in winit's application delegate. That covers Dock and system termination too, which the description says are out of scope.

### 🟡 1 · The winit delegate patching now lives in two files and needs one home

`internal/backends/winit/macos.rs:91` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

Whoever upgrades winit pays for this. Two separate places now patch winit's private `WinitApplicationDelegate` class at runtime, and only one of them carries the TODO that marks the workaround for removal. If someone follows that TODO, replaces winit's delegate with a proper Slint delegate class and deletes this one, nothing warns them about the second copy. `AnyClass::get` would just return `None`, and Quit would silently go back to calling `terminate:`, skipping cleanup after the event loop.

The new copy in `internal/backends/winit/macos.rs:88-106`:

```rust
    // Winit 0.30 does not expose a replaceable application delegate.
    let selector = sel!(applicationShouldTerminate:);
    if let Some(class) = AnyClass::get(c"WinitApplicationDelegate")   // ← private winit class name, 2nd copy
        && class.instance_method(selector).is_none()
    {
        unsafe {
            objc2::ffi::class_addMethod(
                (class as *const AnyClass).cast_mut(),
                selector,
                core::mem::transmute::<
                    unsafe extern "C-unwind" fn(*mut AnyObject, Sel, *mut AnyObject) -> usize,
                    Imp,
                >(should_terminate),
                c"Q@:@".as_ptr(),
            );
```

The existing copy in `internal/backends/winit/lib.rs:607-635`, the only one with the migration TODO:

```rust
    // This is done at runtime because winit 0.30 doesn't allow replacing its delegate.
    // TODO: Replace with a proper delegate class when upgrading to the next winit version.   // ← names only this site
    #[cfg(target_os = "macos")]
    fn disable_macos_automatic_shortcut_localization() {
        ...
        if let Some(cls) = AnyClass::get(c"WinitApplicationDelegate")
            && cls.instance_method(sel).is_none()
        {
            unsafe { objc2::ffi::class_addMethod(/* ... */ c"B@:@".as_ptr()); }
```

The two copies are installed from different places: `SharedBackendData::new` calls the localization one (`lib.rs:545`), and `BackendBuilder::build` calls the termination one (`lib.rs:429-430`).

> 🧭 **Alternative:** Move `disable_macos_automatic_shortcut_localization` into `macos.rs`, next to `install_termination_handler`.
> - Factor the shared part into one function, for example `add_winit_delegate_method(sel, imp, types)`, that owns the `"WinitApplicationDelegate"` lookup, the `instance_method(..).is_none()` guard and the `class_addMethod` call. Both installers become one-line calls to it.
> - Move the module-level "replace with a proper delegate class on the next winit upgrade" TODO next to that function, so the migration covers both selectors at once.
> - Both methods must still be added only if the delegate doesn't already define them.

**Checked and cleared:**
- **Owning layer:** handling termination in the application delegate is a better owner than the earlier menu-item approach.
- **No new event path:** the delegate reuses the existing generation-tagged `CustomEvent::Exit`, whose handler is in `event_loop.rs:178`.
- **`native_quit_active` is not a duplicate flag:** `not_running_event_loop` is put back after every pump (`event_loop.rs:393`), so it can't express "a pumped loop is still active between `process_events` calls". The new flag records something no existing field does.
- **Clean net diff:** the earlier `muda.rs` and `winitwindowadapter.rs` changes are fully reverted. The final change touches only `lib.rs`, `macos.rs`, `Cargo.toml` and the new test.