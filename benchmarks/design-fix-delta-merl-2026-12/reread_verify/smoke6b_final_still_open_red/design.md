<!-- punchcard design 1/2 sha=e923c6039dc8e8f6c66f27fab14faa264e1989f3 base=04d8f100c915a61fe3d8764978e2518ebb1a14f0 -->
## 🔴 Wrong shape. Talk before more code.

Stop and discuss #1 with a human before the next regression check; the delta adds no new structural hazard.

Design re-read 1/2 · `3d054a76e` → `e923c6039` · base `04d8f100c`

| # | finding | now |
|---|---|---|
| 1 | `Server` pairs capability keys inside `src/lsp.rs:130` instead of a separate registry | ❌ still open |

### 🔴 1 · `Server` pairs capability keys inside `src/lsp.rs:130` instead of a separate registry

`src/lsp.rs:130` · The delta left `src/lsp.rs` untouched, so each `Server` method still pairs its LSP method with its provider key inline (*John Ousterhout, A Philosophy of Software Design*):

```rust
// 🔴 NOW IN PR — src/lsp.rs:130 (Server::definition)
let method = ("textDocument/definition", "definitionProvider"); // ← pair hand-written here
self.request(method, path, text, (line, col))
// ...
// 🔴 NOW IN PR — src/lsp.rs:141 (Server::implementation)
let method = ("textDocument/implementation", "implementationProvider"); // ← and again here
self.request(method, path, text, (line, col))
```

```rust
// 🟢 TARGET SHAPE (sketch) — comments-only: one registry owns method ↔ provider pairing;
// Server methods name the method only; definition and implementation must keep working.
```

Next: stop — hand to a human.
