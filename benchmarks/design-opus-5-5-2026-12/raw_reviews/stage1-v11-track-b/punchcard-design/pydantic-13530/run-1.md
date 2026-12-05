## 🟠 Reshape #1 before merge.

The sharing idea is sound, and the PR gives a measured RSS saving for its target workload. One thing needs reworking before merge. The cache key for `default` nodes is a hand-packed bitfield that copies the struct's fields by hand, and nothing checks that the two stay in sync. Make the struct derive its own key before this lands.

### 🟠 1 · Derive the shared-node key from the node's own fields, not a hand-packed bitfield

`pydantic-core/src/validators/with_default.rs:149` · *Principle:* **Treat duplicated knowledge as a defect on sight**. John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

The `default` node can now only be shared safely if `flags` encodes every field of `WithDefaultValidator` that affects behaviour. That list is written out a second time, as bit shifts, about 60 lines away from the struct (`with_default.rs:91`), and nothing ties the two together. Suppose someone later adds a schema option to the struct, or `OnError` gains a fourth variant and overflows its two bits at `<< 3`. The key will silently treat different nodes as equal, and some fields will run with another field's settings. This happens in the core builder, which every model's schema build goes through.

This is the key projection in `validators/with_default.rs:144-150`:

```rust
let (default_object, default_kind) = match &default {
    DefaultType::None => (None, 0),
    DefaultType::Default(obj) => (Some(obj), 1),
    DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),  // ← encoding #1
};
let flags =
    default_kind | (on_error as u32) << 3 | u32::from(validate_default) << 5 | u32::from(copy_default) << 6;  // ← must track every struct field by hand
```

The same `DefaultType` encoding is copied into `serializers/type_serializers/with_default.rs:37-40`, even though `DefaultType` lives in `validators/with_default.rs:28`:

```rust
let (default_object, default_kind) = match &default {
    DefaultType::None => (None, 0),
    DefaultType::Default(obj) => (Some(obj), 1),
    DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),  // ← encoding #2, must match #1
};
```

> 🧭 **Alternative:** Move the encoding next to the data:
> - Add one method on `DefaultType`, in `validators/with_default.rs`, that returns `(Option<&Py<PyAny>>, u32)`. Both the validator and the serializer call it, so the duplicated match goes away.
> - Give `WithDefaultValidator` and `WithDefaultSerializer` a `fn shared_key(&self) -> SharedNodeKey`. Write it as an exhaustive destructure, e.g. `let Self { default, on_error, validator, validate_default, copy_default, name: _, undefined: _ } = self;`, so adding a field without a decision about the key no longer compiles.
> - Better still, make `SharedNodeKey` hold typed fields (`on_error: OnError`, `validate_default: bool`, …) via derived `Hash`/`Eq` instead of a packed `u32`. Then a new `OnError` variant can't collide.
>
> The sharing behaviour and the measured RSS saving stay the same. Only where the "which fields make two nodes equivalent" rule lives changes.

---

Checked and found sound:

- **Cache lifetime.** `shared_nodes` lives on `DefinitionsBuilder` and is dropped with it (`definitions.rs:162-166`). That matches how `definitions` and `use_prebuilt` are already scoped to one build, and no module-level state was added.
- **Why keying on the inner node's address works.** It relies on leaf nodes already being shared statics, such as `STRICT_STR_VALIDATOR` / `LAX_STR_VALIDATOR` in `validators/string.rs:26-40`. The new cache builds on that existing reuse pattern instead of adding a parallel one.
- **The `nullable` key.** `NullableValidator` has only `validator` and a `name` derived from it (`validators/nullable.rs:17-20`), so its key covers everything that defines the node.
- **The measurement.** The PR reports a measured RSS reduction on the target workload (−21.2%) and openly states there is no gain on `google-genai`. It also says the gain comes from repeated field shapes within each build. The optimization meets the evidence bar for its stated scope.