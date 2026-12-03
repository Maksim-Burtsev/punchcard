## 🟠 Ship after #1.

Fix #1 before merging, because the new handler cancels every macOS termination request, including the system's own logout, restart and shutdown. #2 can go in this PR or a follow-up.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Logging out, restarting or shutting down with a Slint app running gets cancelled | `internal/backends/winit/macos.rs:73` |
| 2 | 🟡 DESIGN | The new termination paths have no test that PR CI runs on macOS | `internal/backends/winit/tests/default_quit.rs` |

---

### 🔴 1 · Logging out, restarting or shutting down with a Slint app running gets cancelled

`internal/backends/winit/macos.rs:73` · Any macOS user who logs out, restarts or shuts down while a Slint event loop is running has that action cancelled by the app.

The injected `applicationShouldTerminate:` at `internal/backends/winit/macos.rs:73` doesn't check where the request came from. Whenever a loop is active, it returns `NSTerminateCancel`:

```rust
            if !backend.native_quit_active.get() {
                return TERMINATE_NOW;
            }
            let generation =
                backend.event_loop_generation.load(std::sync::atomic::Ordering::Relaxed);
            match backend
                .event_loop_proxy
                .send_event(crate::SlintEvent(crate::CustomEvent::Exit(generation)))
            {
                Ok(()) => TERMINATE_CANCEL, // ← also the reply to loginwindow's quit event
                Err(_) => TERMINATE_NOW,
            }
```

At logout, restart and shutdown, loginwindow sends the quit Apple event, and that event reaches this same delegate method. Under AppKit's contract, a cancel reply aborts the whole session change. `run()` then returns and the process may well exit, but the logout has already been called off and the user has to start it again. If the app outlives `run()` (it runs the loop again, or has a tray), every logout is blocked. AppleScript `quit` gets a "user canceled" reply for the same reason. I traced this by reading the code against AppKit's documented contract and didn't run a logout. The final commit says logout and shutdown are untested. The PR description still says "Dock/system termination remains outside this PR", which stopped being true when the last commit moved from the menu item to the delegate.

> 🔧 **Fix:** a termination the system starts (logout, restart, shutdown) is never answered with a plain cancel. It either proceeds or is deferred and later answered. The default Quit menu, Command-Q and Dock Quit still return from `run()` with cleanup, as the current test modes check. Update the description so it covers which termination sources are now handled.

---

### 🟡 2 · The new termination paths have no test that PR CI runs on macOS

The cases below in `internal/backends/winit/macos.rs` and `lib.rs` have no test. The new `default_quit` test is skipped for a winit-only PR on macOS: `.github/workflows/ci.yaml:63` runs workspace tests on macOS only for full CI or when the `qt` path filter matches. On other platforms it is an empty `main`.

| Case | Input | Expected |
|---|---|---|
| Native Quit on macOS in PR CI | this PR's own change set (winit files only) | `default_quit` runs on the macOS PR job, not only in the scheduled full CI |
| Backend gone | the `SharedBackendData` is dropped (the `Weak` is dead), then `[NSApp terminate:]` | the reply is `NSTerminateNow` and the process exits |
| Proxy send fails | the event loop proxy is closed while `native_quit_active` is true, then `terminate:` | the reply is `NSTerminateNow` and the process exits |
| A Quit queued in one run doesn't end the next run | a native Quit and a `quit_event_loop()` in the same run, then a second `app.run()` | the second run continues until its own quit (`restart` only checks the idle reply now and never queues a stale `Exit`) |
| Quit between pumps, then the app switches to `run()` | `process_events` returns `Continue`, Cmd-Q, then `slint::run_event_loop()` | `run()` returns. Today the generation bump drops the queued `Exit` after AppKit was already told to cancel |

> 🔧 **Fix:** each row has a test that goes red with the change reverted, and the macOS PR job runs `default_quit` when the winit backend changes. The 14 existing modes keep passing.

---

Out of scope, but look at this: the commit says pumped loops staying "active" between `process_events` calls is deliberate. The side effect is that a host that stops pumping silently loses a Quit it has already cancelled, and the same happens if a callback panics past `run_event_loop`, since nothing resets the flag on that path.

Nothing was built or run for this review, by your instruction and because the winit and muda sources weren't available offline. All AppKit behaviour above comes from reading the code against AppKit's documented contract. The temporary worktrees have been removed.
