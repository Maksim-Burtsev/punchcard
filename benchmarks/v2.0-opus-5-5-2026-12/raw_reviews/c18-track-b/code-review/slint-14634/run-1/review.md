7 findings (4 🔴 Important, 3 🟡 Nit):

1. 🔴 Important `internal/backends/winit/macos.rs:81`: Logging out, restarting or shutting down the Mac can be blocked by any running Slint app. While the loop is running, `should_terminate` always answers `NSTerminateCancel` (0) and only posts an `Exit` event. AppKit reads that answer as the app refusing to quit and stops the logout, even though the process then exits a moment later. Fix: return `NSTerminateLater` (2) and call `[NSApp replyToApplicationShouldTerminate:YES]` once the event loop has returned and cleanup is done. Otherwise, at least avoid cancelling a termination the system started.

   Failure scenario: A Slint app is open and the user picks Apple menu > Log Out. AppKit sends `terminate:`, the delegate returns 0, and macOS shows that the app interrupted logout. The app then leaves its loop and exits, so the user has to start the logout again.

2. 🔴 Important `internal/backends/winit/lib.rs:1011`: Apps that drive Slint through `process_events` can end up unable to quit. After a pump returns `Continue`, `native_quit_active` stays true until the next pump, so a Quit that arrives between pumps is cancelled and only queues an `Exit`. If the host stops pumping or ignores `Break`, nothing ever ends the process. The change also adds an AppKit selector to winit's delegate class, which affects every process that links this backend. Fix: only cancel termination while a winit dispatch is actually running, or use `NSTerminateLater` and reply when the loop finishes. Also document that Quit now depends on the app acting on `Break`.

   Failure scenario: A host app pumps Slint from its own loop and treats `Break` as "no more windows" instead of exiting. Cmd-Q is cancelled, `Exit` turns into `Break`, the host keeps going, and the process never terminates. Before this change, Cmd-Q terminated it.

3. 🔴 Important `internal/backends/winit/lib.rs:987`: If `loop_state.run()` or `pump_events()` panics, `native_quit_active` is never reset to false. Winit re-raises callback panics after the loop, and an app that catches the panic and keeps running then has every later Quit cancelled. `send_event` never fails here because `not_running_event_loop` keeps the loop alive, so nothing falls back to `TERMINATE_NOW` and the queued `Exit` sits there unused. Fix: reset the flag with a drop guard instead of plain `set` calls before and after.

   Failure scenario: A Slint callback panics, winit re-raises it from `run_event_loop`, and the app recovers with `catch_unwind`. From then on Cmd-Q returns `NSTerminateCancel` and the app cannot be quit from the menu.

4. 🔴 Important `internal/backends/winit/macos.rs:82`: The `Err(_) => TERMINATE_NOW` branch cannot run in practice. The backend keeps the winit `EventLoop` in `not_running_event_loop`, so `EventLoopProxy::send_event` always succeeds. The only real guard is `native_quit_active`, and when that flag is wrong (see the panic finding), Quit is silently swallowed. Fix: don't rely on `send_event` failing, and check that a loop is actually running before cancelling.

   Failure scenario: `native_quit_active` is wrongly true while no loop runs. `send_event` returns `Ok`, the reply is cancel, and the `Exit` is later ignored because the generation no longer matches.

5. 🟡 Nit `internal/backends/winit/macos.rs:91`: The handler is attached only if winit has already registered a class named exactly `WinitApplicationDelegate`, and the `class_addMethod` result is ignored. If a winit update renames the class or registers it later, or the method can't be added, the feature turns off with no warning and Quit goes back to skipping cleanup. Fix: check the `class_addMethod` return value, and add a debug assertion or log when the class isn't found.

   Failure scenario: A winit 0.30.x patch release renames the delegate class. `AnyClass::get` returns `None`, Cmd-Q kills the process without running destructors again, and only the macOS-only subprocess test would catch it.

6. 🟡 Nit `internal/backends/winit/macos.rs:71`: Calling `QUIT_BACKEND.with` inside the `C-unwind` callback panics if AppKit calls the delegate while thread-local storage is being torn down. In that case the panic unwinds into Objective-C. Fix: use `QUIT_BACKEND.try_with(...)` and fall back to `TERMINATE_NOW`.

   Failure scenario: `terminate:` reaches the delegate while the main thread's TLS destructors run (late in exit, or from an atexit-driven path). `with` panics with "cannot access a Thread Local Storage value during or after destruction", which unwinds through AppKit frames.

7. 🟡 Nit `internal/backends/winit/tests/default_quit.rs:170`: The comment "AppKit dispatches native menu actions outside Slint callbacks." sits above the external/terminate/shortcut dispatch branch, not above the code it describes, and it doesn't say why this matters. Fix: move the comment to the code it explains and reword it, or delete it.

   Failure scenario: Rule in docs/internal/writing-style-guide.md (pulled in by CLAUDE.md), Code Comments section: "A comment must carry information that isn't in this repository" and "describe what the code *is*". This comment is out of place and unclear.
