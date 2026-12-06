## 🟢 Right shape.

Ready for `/punchcard`. The worker's existing request path now carries a snapshot of the document's version and checks it against `Docs` when an answer arrives, and no new layer or second copy of state was added.

| # | Check | Assessment | Location |
|---|---|---|---|
| 1 | 🟢 **LAYER** | The re-ask rule for `-32801`/`-32800`/`-32802` stays in the generic worker, next to the other JSON-RPC error codes. Nothing upstream branches on which server is running. | `src/lsp/worker.rs:20` |
| 2 | 🟢 **HOME** | `Docs` remains the only place that bumps `version`. `Request` copies it once, when the request is made, and doesn't keep a second counter. | `src/lsp/worker.rs:503` |
| 3 | 🟢 **HOUSE PATTERN** | The new `same_text` lookup walks `self.docs.open` the same way the code that resolves answer locations already does in the same function. | `src/lsp/worker.rs:610` |
| 4 | 🟢 **SCOPE** | Single-hat diff: one field, one constant and one guard in `answered`, plus tests and the test server's capabilities. No restructuring is mixed in. | `src/lsp/worker.rs:612` |

```rust
// 🟢 IN PR — src/lsp/worker.rs:610 (version stamp checked against authoritative Docs)
let same_text = (self.docs.open.iter())
    .any(|d| d.uri == request.uri && d.version == request.version);
if outdated && same_text && !request.asked_again {
    request.asked_again = true;
    self.held.push(request);
```