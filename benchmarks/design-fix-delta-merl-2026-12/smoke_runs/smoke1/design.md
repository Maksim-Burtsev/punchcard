<!-- punchcard design 0/2 sha=3d054a76e560d2f614eac12a8f518f53f54bb6fd base=04d8f100c915a61fe3d8764978e2518ebb1a14f0 -->
## 🟢 Right shape.

Ready for `/punchcard` — each request method names its capability once at `Server`, the worker gates and classifies replies, and `d` only renders the outcome.

| # | Check | Assessment | Location |
|---|---|---|---|
| 1 | 🟢 **HOME** | Method and its provider key are paired once per public request, then travel on `Ask`/`Request` | `src/lsp.rs:130` |
| 2 | 🟢 **LAYER** | Capability gate sits in the worker's release, where `initialize` capabilities are owned | `src/lsp/worker.rs:417` |
| 3 | 🟢 **LAYER** | Error classification (retryable vs failed) stays in the worker; app only words `Failed` | `src/lsp/worker.rs:602` |
| 4 | 🟢 **SCOPE** | No second method list remains in the worker; callers of `request` unchanged | `src/lsp.rs:141` |

```rust
// 🟢 IN PR — src/lsp/worker.rs:435 (one capability check, read from initialize's reply)
    fn serves(&self, provider: &str) -> bool {
        !matches!(
            self.capabilities.get(provider),
            None | Some(Value::Null | Value::Bool(false))
        )
    }
```

Next: proceed.
