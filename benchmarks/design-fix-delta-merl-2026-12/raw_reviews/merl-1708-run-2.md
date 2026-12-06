## 🟡 Right shape, notes #1.

Mergeable as is: the BOM note is local, non-blocking cleanup and can go to `/punchcard` alongside the rest of the delta.

### 🟡 1 · Served text re-adds the buffer's BOM and then strips it by character

`src/app/background.rs:383` · The BOM rule now lives in two places: `Buffer` strips it on load and owns the `bom` flag, while `served_text` round-trips through `to_bytes` and string-matches U+FEFF (*John Ousterhout, A Philosophy of Software Design*; *Martin Fowler, Refactoring*):

```rust
// 🔴 NOW IN PR — src/app/background.rs:383 (App::served_text)
let text = String::from_utf8_lossy(&self.buf.to_bytes()).into_owned(); // ← re-encodes, BOM re-added
match text.strip_prefix('\u{feff}') {                                   // ← second copy of BOM rule
    Some(without_bom) => without_bom.to_owned(),
    None => text,
}
// 🔴 NOW IN PR — src/buffer.rs:106 (Buffer load, the BOM's owner)
let bom = bytes.starts_with(BOM);
let text = String::from_utf8_lossy(bytes.strip_prefix(BOM).unwrap_or(bytes));
```

```rust
// 🟢 TARGET SHAPE (sketch) — Buffer stays the one home of the BOM; to_bytes keeps its output
pub fn text(&self) -> String { /* lines joined with own newline + trailing nl */ } // proposed
pub fn to_bytes(&self) -> Vec<u8> { /* BOM if self.bom, then self.text() */ }
// src/app/background.rs — no BOM knowledge outside Buffer
fn served_text(&self) -> String { self.buf.text() } // 🟢 must keep the CRLF/trailing-newline shape
```