## 🟢 Right shape.

This is ready for `/punchcard`. Each of the seven review fixes sits in the module that already owned that concern, and the readiness state is still derived from one place rather than copied.

| # | Check | Assessment | Location |
|---|---|---|---|
| 1 | 🟢 **LAYER** | The worker detects a refused `initialize` and kills the child. The 30 s restart-or-Down rule stays in `Server`. | `src/lsp/worker.rs:497` |
| 2 | 🟢 **HOME** | `serverStatus` now overwrites the existing `quiescent` field, which `ready()`/`showing()` still read. No second readiness flag was added. | `src/lsp/worker.rs:552` |
| 3 | 🟢 **HOME** | `Launch` carries `settings` next to `options`. The worker answers `workspace/configuration` from that one value, matching each item's `section`. | `src/lsp.rs:23` |
| 4 | 🟢 **SCOPE** | The nested-project venv rule extends the existing `venv` candidate chain inside the finder. `checkouts`/`Borrowed` are unchanged. | `src/servers.rs:248` |

```rust
// 🟢 IN PR — src/lsp/worker.rs:509 (configuration answered from the caller's settings)
"workspace/configuration" => (params["items"].as_array().into_iter().flatten())
    .map(|item| match item["section"].as_str() {
        Some(section) => (section.split('.'))
            .fold(&self.settings, |v, k| &v[k])
            .clone(),
        None => Value::Null,
    })
    .collect(),
```