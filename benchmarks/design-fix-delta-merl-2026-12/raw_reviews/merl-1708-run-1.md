## 🟡 Right shape, notes #1…#2.

The fixes land where they belong (the `Servers` pool, `Search` staleness, picker paths that match the house style). Two small cases of the same knowledge kept in two places can be cleaned up whenever convenient.

| # | Severity | Issue | Location |
|---|---|---|---|
| 1 | 🟡 **NOTE** | Served text adds the BOM through `to_bytes` and then strips it back off, duplicating `Buffer`'s BOM handling | `src/app/background.rs:383` |
| 2 | 🟡 **NOTE** | `idle` and `missing` are two lists that both mean "this key waits for `d`" | `src/app/served.rs:18` |

---

### 🟡 1 · Served text adds the BOM through `to_bytes` and then strips it back off, duplicating `Buffer`'s BOM handling

`Buffer` already stores its lines without the BOM and is the only place that adds or removes it. `served_text` builds the bytes that would go to disk, then removes the BOM by hand, so a second piece of code now knows about the BOM (*John Ousterhout, A Philosophy of Software Design*; *Andrew Hunt & David Thomas, The Pragmatic Programmer*):

```rust
// 🔴 NOW IN PR — src/app/background.rs:383 (App::served_text)
let text = String::from_utf8_lossy(&self.buf.to_bytes()).into_owned(); // ← BOM added here
match text.strip_prefix('\u{feff}') {                                 // ← then stripped here
    Some(without_bom) => without_bom.to_owned(),
    None => text,
// ...
// 🔴 NOW IN PR — src/buffer.rs:198 (Buffer::to_bytes, the format's only home)
let mut out = if self.bom { BOM.to_vec() } else { Vec::new() };
```

```rust
// 🟢 TARGET SHAPE (sketch) — Buffer owns the split between text and disk framing; BOM/CRLF stay there:
// proposed: Buffer::text(&self) -> String   // lines + line ending + trailing newline, no BOM
// to_bytes(): BOM prefix + self.text()       // 🟢 the disk write keeps the BOM as today
// served_text(): self.buf.text()             // 🟢 no BOM knowledge left in background.rs
```

---

### 🟡 2 · `idle` and `missing` are two lists that both mean "this key waits for `d`"

The new `missing` list repeats the rule `idle` already follows: skip the key when a file is shown, look again when `d` asks. This one rule now has two lists and two branches that must be kept in step (*John Ousterhout, A Philosophy of Software Design*; *Martin Fowler, Refactoring*):

```rust
// 🔴 NOW IN PR — src/app/served.rs:18 (Servers fields)
    idle: Vec<(&'static str, PathBuf)>,
    missing: Vec<(&'static str, PathBuf)>,
// 🔴 NOW IN PR — src/app/served.rs:128 (Servers::serving)
        if self.idle.contains(&key) {
            if !asked {
                return None;                                // ← rule, copy 1
            }
            self.idle.retain(|k| *k != key);
        }
        if self.missing.contains(&key) && !asked {
            return None;                                    // ← same rule, copy 2
```

```rust
// 🟢 TARGET SHAPE (sketch) — one list of keys that wait for d; it still holds stopped AND not-found keys:
// proposed field: waits_for_d: Vec<(&'static str, PathBuf)>
// show (asked == false): key listed → return None      // 🟢 one branch instead of two
// retire on idle / finder miss: push key once           // 🟢 both causes fill the same list
// successful find on d: remove key                      // 🟢 keeps the retry-on-d rule
```