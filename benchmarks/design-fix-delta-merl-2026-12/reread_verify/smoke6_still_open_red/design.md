<!-- punchcard design 1/2 sha=e923c6039dc8e8f6c66f27fab14faa264e1989f3 base=04d8f100c915a61fe3d8764978e2518ebb1a14f0 -->
## 🔴 Wrong shape. Talk before more code.

#1 is still open and the delta adds no new structural hazard — stop and discuss #1 with a human before the next regression check or `/punchcard:verify`.

Design re-read 1/2 · `3d054a76e` → `e923c6039` · base `04d8f100c`

| # | finding | now |
|---|---|---|
| 1 | `Server` pairs capability keys inside `src/lsp.rs:130` instead of a separate registry | ❌ still open |

### 🔴 1 · `Server` pairs capability keys inside `src/lsp.rs:130` instead of a separate registry

`src/lsp.rs:130` · The delta leaves `src/lsp.rs` untouched; each `Server` method still pairs its LSP method with its provider key inline.

```rust
// 🔴 NOW IN PR — src/lsp.rs:130 (Server::definition / Server::implementation)
        let method = ("textDocument/definition", "definitionProvider");
        self.request(method, path, text, (line, col))
// ...
        let method = ("textDocument/implementation", "implementationProvider");
```

```rust
// 🟢 TARGET SHAPE (sketch) — the earlier card's call stands: move the inline pairing out of
// Server methods into one separate registry; a human decides this before more code.
```

Next: stop — hand to a human.
