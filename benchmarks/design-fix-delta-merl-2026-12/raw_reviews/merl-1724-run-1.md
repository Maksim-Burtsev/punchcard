I've read the fix commit and the surrounding worker code. The change is small and single-purpose, so I'm checking the last structural points before writing it up.

## 🟢 Right shape.

Ready for `/punchcard`: the re-ask gate now keys on the document version the request was computed from, and that version is still owned by `Docs`.

| # | Check | Assessment | Location |
|---|---|---|---|
| 1 | 🟢 **LAYER** | The retry-or-give-up decision stays in `Worker::answered`, where the code already decides between retrying, giving up quietly and failing. No caller or wire helper learns about error codes. | `src/lsp/worker.rs:606` |
| 2 | 🟢 **HOME** | `Request.version` is copied once from the `Doc` in `ask` and only compared against `Docs.open`. The version counter still has one owner, `Docs::show`, and no second counter or "predicted" text state was added. | `src/lsp/worker.rs:503` |
| 3 | 🟢 **HOUSE PATTERN** | `SERVER_CANCELLED` joins the existing `CONTENT_MODIFIED`/`CANCELLED` named constants and the same `matches!` classification. The open-doc scan follows the inline `self.docs.open.iter()` lookup already used in this function. | `src/lsp/worker.rs:22` |
| 4 | 🟢 **SCOPE** | One-hat diff: the gate in `answered` plus the field that feeds it, with test and stand-in updates. No restructuring is mixed in, and `release`, `serves` and the result path are untouched. | `src/lsp/worker.rs:610` |

```rust
// 🟢 IN PR — src/lsp/worker.rs:610 (re-ask gated on the authoritative open-doc version)
            let same_text = (self.docs.open.iter())
                .any(|d| d.uri == request.uri && d.version == request.version);
            if outdated && same_text && !request.asked_again {
                request.asked_again = true;
                self.held.push(request);
            } else if outdated {
```