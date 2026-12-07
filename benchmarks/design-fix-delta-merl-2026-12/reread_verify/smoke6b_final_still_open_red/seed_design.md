<!-- punchcard design 0/2 sha=3d054a76e560d2f614eac12a8f518f53f54bb6fd base=04d8f100c915a61fe3d8764978e2518ebb1a14f0 -->
## 🔴 Wrong shape. Talk before more code.

Stop and discuss #1 before more code.

### 🔴 1 · `Server` pairs capability keys inside `src/lsp.rs:130` instead of a separate registry

`src/lsp.rs:130` · Deliberate test blocker: `src/lsp.rs:130` still pairs methods with provider keys inline.

```rust
// 🔴 NOW IN PR — src/lsp.rs:130
// capability key paired inline in Server method
```

```rust
// 🟢 TARGET SHAPE (sketch) — remove inline pairing from src/lsp.rs:130 into a separate registry
```

Next: stop — hand to a human.
