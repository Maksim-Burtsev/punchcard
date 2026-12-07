## 🟠 Reshape #1 before merge.

Before `/punchcard`, give one owner to the question "would a `d` press reach `define()` now?". Today the late answer is held back by a list of key interceptors written out by hand, and this fix had to add a third entry to it.

| # | Severity | Issue | Location |
|---|---|---|---|
| 1 | 🟠 **RESHAPE** | Late-answer gate hand-copies the key router's interceptor list | `src/app/background.rs:335` |
| 2 | 🟡 **NOTE** | Drop sweeps every `None` walk, unable to tell lent from consumed | `src/app/background.rs:283` |

---

### 🟠 1 · Late-answer gate hand-copies the key router's interceptor list

`definition_tick` sends the answer in as a fake `d` key through `key_at`, so it has to know everything that can take a key first. That knowledge already lives in `tutor::card_key` and the mode/picker routing, and the copy went out of sync once in this PR (the tutor card) (*John Ousterhout, A Philosophy of Software Design*; *Steve McConnell, Code Complete*):

```rust
// 🔴 NOW IN PR — src/app/background.rs:335 (definition_tick)
let card_takes_keys = self.tutor.as_ref().is_some_and(|t| t.card_up()); // ← 3rd copy, added here
if self.mode != Mode::Normal || self.picker.is_some() || card_takes_keys { // ← hand list
    return false;
}
if search.told.is_some() {
    self.key(KeyEvent::new(KeyCode::Char('d'), KeyModifiers::NONE)); // ← goes in via key_at
// 🔴 NOW IN PR — src/tutor.rs:81 (card_key, called first in key_at)
let free = app.mode == Mode::Normal && app.picker.is_none(); // ← same mode/picker pair
```

```rust
// 🟢 TARGET SHAPE (sketch) — key routing owns one predicate: does a d press reach define()?
// The card check, the mode/picker routing and definition_tick all read it. The next overlay
// that takes keys changes one place, and the late answer keeps waiting behind it.
pub(super) fn d_reaches_define(&self) -> bool { /* proposed: mode, picker, tutor card */ }
if !self.d_reaches_define() { return false; }   // 🟢 must replace the hand-listed gate
```

---

### 🟡 2 · Drop sweeps every `None` walk, unable to tell lent from consumed

In `warming`, `kind -> None` now means two things: "lent to the search" (left by `ask`) and "already consumed" (left by `external_files`). The drop works out which walks it lent by sweeping every `None`, and the `warm_up` guard reads that same map (*Martin Kleppmann & Chris Riccomini, Designing Data-Intensive Applications*):

```rust
// 🔴 NOW IN PR — src/app/background.rs:283 (drop_search)
self.warming.retain(|_, walk| walk.is_some());          // ← also clears consumed tombstones
// 🔴 NOW IN PR — src/app/background.rs:204 (ask)
let warming = (self.warming.iter_mut())
    .filter_map(|(kind, walk)| walk.take().map(|w| (*kind, Some(w)))) // ← lent: leaves None
// 🔴 NOW IN PR — src/app/external.rs:956 (external_files)
let warm = self.warming.insert(kind, None).flatten();   // ← consumed: also leaves None
```

```rust
// 🟢 TARGET SHAPE (sketch) — the Search records which walks it borrowed. A drop forgets only
// those kinds, so tombstones left by external_files (consumed or rootless kinds) stay put.
struct Search { place: Place, since: Instant, told: Option<Told>, lent: Vec<Kind> } // proposed
for kind in &search.lent { self.warming.remove(kind); } // 🟢 replaces the blanket retain
```