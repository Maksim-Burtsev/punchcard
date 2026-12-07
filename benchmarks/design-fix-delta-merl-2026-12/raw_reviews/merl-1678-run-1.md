## 🟢 Right shape.

Ready for `/punchcard`: each fix stays in the layer that already owns its concern, and the client still gets its settings from the caller rather than knowing about any one language.

| # | Check | Assessment | Location |
|---|---|---|---|
| 1 | 🟢 **LAYER** | The worker serves `workspace/configuration` from the caller-supplied `Launch.settings` and has no Python- or venv-specific branch | `src/lsp/worker.rs:509` |
| 2 | 🟢 **HOME** | `settings` sits next to `options` on `Launch` and is copied once into the `Worker`, so only one struct holds it | `src/lsp.rs:23` |
| 3 | 🟢 **HOUSE PATTERN** | The worktree venv fallback extends the existing `venv` candidate chain in `servers.rs` instead of adding a second lookup | `src/servers.rs:248` |
| 4 | 🟢 **SCOPE** | Each change is one review card (refused `initialize`, a single `stop`, the quiescent flag, answer paths, nested venv, theme save) plus its test; there is no unrelated restructuring | `src/lsp/worker.rs:342` |

```rust
// 🟢 IN PR — src/lsp/worker.rs:509 (settings are caller data, looked up by dotted section)
"workspace/configuration" => (params["items"].as_array().into_iter().flatten())
    .map(|item| match item["section"].as_str() {
        Some(section) => (section.split('.'))
            .fold(&self.settings, |v, k| &v[k])
            .clone(),
        None => Value::Null,
    })
```

Two candidates were considered and dropped:
- **Open-file lookup by URI in `answered` (`src/lsp/worker.rs:581`):** it scans `docs.open` directly. It's a small internal cleanup in the same module, and that module already iterates `docs.open` at `:568`.
- **Regex edit for the table header in `theme::save` (`src/theme.rs:760`):** it extends the regex approach `save` already uses for the `theme` line on the same config, and no TOML-editing crate is in the dependencies.