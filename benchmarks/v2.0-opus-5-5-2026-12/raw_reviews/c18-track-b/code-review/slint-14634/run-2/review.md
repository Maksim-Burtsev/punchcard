6 findings (4 🔴 Important, 2 🟡 Nit):

1. 🔴 Important `internal/backends/winit/macos.rs:82`: On macOS, a running Slint app now cancels system logout, restart and shutdown. `should_terminate` always replies `NSTerminateCancel` (0) while a loop runs, and AppKit treats that as the app refusing to quit. Fix: reply `NSTerminateLater` (2), then call `[NSApp replyToApplicationShouldTerminate:YES]` once the loop has returned and cleanup has run. Another option is to pass `NSTerminateNow` through when the quit comes from a logout or power-off Apple event.

   Failure scenario: The user picks Log Out or Shut Down while a Slint app is in `slint::run_event_loop()`. The handler sends Exit and returns 0, so macOS aborts the logout or shutdown and says the app canceled it. The user has to start the logout again.

2. 🔴 Important `internal/backends/winit/lib.rs:990`: A nested `run_event_loop` or `process_events` call that fails turns off native Quit handling for the outer loop that is still running. Both functions set `native_quit_active` to true and then to false (or false on Err) no matter what, even when `run()`/`pump_events()` fails at once with "Nested event loops are not supported". Fix: save the previous value and restore it, or only change the flag after the loop has actually been taken from `not_running_event_loop`.

   Failure scenario: A callback calls `slint::run_event_loop()` while the main loop is running, which errors right away and sets `native_quit_active=false`. The outer loop keeps running. Cmd-Q now gets TERMINATE_NOW and the process exits without returning from the event loop or running Drop cleanup.

3. 🔴 Important `internal/backends/winit/lib.rs:1008`: After a pump returns `Continue`, `native_quit_active` stays true until a later pump returns `Exit`. An app that pumps for a while and then stops calling `process_events` without a quit leaves the flag set. A later native Quit is then cancelled and its Exit event is dropped as stale, so the app can no longer be quit. Fix: clear the flag when the pumped run is abandoned, for example when `run_event_loop` bumps the generation, or check that a pump is actually in progress.

   Failure scenario: The app pumps with `process_events`, then stops pumping and drives AppKit some other way, for example by calling `run_event_loop` later or leaving a native modal loop open. Cmd-Q gets TERMINATE_CANCEL and the Exit carries the old generation, so it is ignored. Quit does nothing.

4. 🔴 Important `internal/backends/winit/lib.rs:987`: If the event loop unwinds from a panic in a callback, `native_quit_active` is never reset. The flag is set before `loop_state.run()` and cleared only on normal return, so a caught panic (`catch_unwind`, as test harnesses and embedders use) leaves it true. Fix: reset the flag with a drop guard.

   Failure scenario: A callback panics, the panic is caught outside `run_event_loop`, and the app keeps going. Every later Cmd-Q or Dock Quit is cancelled and its Exit event is ignored as stale, so the app cannot be quit from the menu.

5. 🟡 Nit `internal/backends/winit/macos.rs:92`: The handler is skipped without any message in some setups. The method is only added if `WinitApplicationDelegate` exists and doesn't already respond to `applicationShouldTerminate:`. If winit renames or changes its delegate, or the app installs its own `NSApp` delegate, native Quit goes back to killing the process with no cleanup and no warning. Fix: log a debug message when the class or selector check fails, or set the handler on the actual `[NSApp delegate]` object's class instead of a hard-coded winit class name.

   Failure scenario: A winit patch release renames the delegate class, or the app sets its own NSApplication delegate. `AnyClass::get` returns None or the method already exists, nothing is installed, and Cmd-Q terminates the process without running destructors.

6. 🟡 Nit `internal/backends/winit/macos.rs:80`: A native Quit only leaves the event loop. Windows stay visible and no `close_requested` callbacks run. If the app returns from `run_event_loop` and keeps working, or runs the loop again, the windows are still on screen, and later Quits during that work kill the process. Fix: check that this partial quit is what you want, or hide the windows or call the close-request handlers before sending Exit.

   Failure scenario: An app runs `run_event_loop()`, saves files after it returns, then shows a confirmation and runs the loop again. Cmd-Q leaves the first loop with windows still open. A Quit during the save is TERMINATE_NOW, so the process exits mid-save.
