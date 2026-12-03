6 findings (4 🔴 Important, 2 🟡 Nit):

1. 🔴 Important `internal/backends/winit/macos.rs:82`: Logging out, restarting or shutting down macOS gets cancelled by any running Slint app. `should_terminate` answers every `applicationShouldTerminate:` with `NSTerminateCancel` (0) while the event loop is active, and the system's quit Apple Event goes through that same path. Fix: return `NSTerminateLater` (2), then call `replyToApplicationShouldTerminate:` once the event loop has exited, or let the process terminate when the request came from a session logout or power-off.

   Failure scenario: A Slint app is running `app.run()`. The user picks Apple menu > Shut Down. AppKit asks the delegate, which returns 0. macOS stops the shutdown and reports that the app cancelled it, even though the app then leaves its event loop on its own.

2. 🔴 Important `internal/backends/winit/lib.rs:1011`: With `process_events` (pump mode), Cmd-Q and Dock Quit can be cancelled and then silently lost. After a pump returns `Continue`, `native_quit_active` stays true until the next pump. If the app stops pumping or later calls `run_event_loop`, the `Exit(generation)` that was sent is either never processed or dropped as stale, because `run_event_loop` increments the generation. Fix: clear the flag when the app stops pumping, or return `NSTerminateNow` when no pump is running.

   Failure scenario: The app pumps a few frames and gets `Continue`. It then enters a different run loop, such as a native modal or another toolkit, or calls `run_event_loop`, which increments the generation. The user presses Cmd-Q. The delegate returns Cancel and queues `Exit(old_gen)`. `user_event` ignores it because the generation no longer matches, so the app neither quits nor leaves its event loop.

3. 🔴 Important `internal/backends/winit/lib.rs:987`: If `loop_state.run()` panics, `native_quit_active` stays true. After that, every native Quit is cancelled and only queues an `Exit` that no running loop will process, so the user cannot quit the app. The flag is set and cleared around `run()` and `pump_events()` by hand, not with a guard. Fix: reset the flag with a drop guard so it also clears when a panic unwinds.

   Failure scenario: A callback panics inside `run_event_loop` and the host catches it with `catch_unwind`, then keeps going (for example, it shows an error dialog using another loop). Cmd-Q now returns `TERMINATE_CANCEL` forever because the flag is still true.

4. 🔴 Important `internal/backends/winit/macos.rs:90`: The handler only takes effect if `WinitApplicationDelegate` is still NSApp's delegate. It is attached to winit's private class by its name string. If the class name changes in a winit update, or a library or the app installs its own NSApp delegate, `AnyClass::get` returns None or the method is never called. The code reports nothing, so cleanup is quietly skipped again. Fix: check that `NSApp.delegate` is an instance of that class, and log a warning or add a test when it is not.

   Failure scenario: A winit 0.30.x update renames the delegate class, or the app uses a crate that calls `setDelegate:`. Cmd-Q then terminates the process with `exit()`, Rust destructors do not run, and nothing logs a warning.

5. 🟡 Nit `internal/backends/winit/macos.rs:55`: `QUIT_BACKEND` is one thread-local slot, and each `Backend::build` overwrites it. `class_addMethod` is skipped after the first install. With more than one backend (for example, one rebuilt after the first is dropped), only the most recently built `SharedBackendData` gets quit requests. Fix: keep the existing link when it can still be upgraded, or document that only one backend is supported.

   Failure scenario: Backend A is built and running. Backend B is built later on the same thread, for example in tests or after a platform swap. The slot now points to B, whose loop is not running, so `native_quit_active` is false and Cmd-Q terminates the process without cleaning up A's loop.

6. 🟡 Nit `internal/backends/winit/tests/default_quit.rs:165`: The comment "AppKit dispatches native menu actions outside Slint callbacks." sits above the `external`/`terminate` branch, which does not dispatch a menu action. That makes it misleading. Fix: move it to the menu-action dispatch branch, or delete it.

   Failure scenario: Rule in docs/internal/writing-style-guide.md (via CLAUDE.md -> AGENTS.md): "A comment must carry information that isn't in this repository" and should describe the code it annotates. Here the comment describes code other than the lines below it.
