## 🟠 Reshape #1…#2 before merge.

Before merge, make the share key come from one typed source per node kind instead of hand-packed bits, and either show a gain on a realistic workload or cut the mechanism back to the part that pays for itself.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | A per-build node cache on the core builder whose only measured gain is on a best-case synthetic workload | `pydantic-core/src/definitions.rs:165` |
| 2 | 🟠 RESHAPE | The share key is a hand-packed copy of the node's fields, written twice | `pydantic-core/src/validators/with_default.rs:149` |

---

### 🟠 1 · A per-build node cache on the core builder whose only measured gain is on a best-case synthetic workload

`pydantic-core/src/definitions.rs:165` · *Principle:* **Refuse structural degradation bought with unmeasured performance** — Martin Fowler (*Refactoring*), David Farley (*Modern Software Engineering*).

Every schema build now carries a second lookup table, keyed by object address, alongside the `ref` definitions. Every wrapper builder that opts in has to keep its key in step with its fields forever. The PR's own numbers show the gain appears only when one model's build repeats the same field shape many times. That is the 2000 × 20 `Optional[str] = None` synthetic case. On `google-genai` (766 models), the one realistic workload measured, it reports "no measurable change". The reason is structural: the cache is dropped at the end of each build, so it only shares nodes inside a single model. Leaf nodes are shared process-wide through statics, such as `pydantic-core/src/validators/string.rs:26` (`static STRICT_STR_VALIDATOR: LazyLock<Arc<CombinedValidator>>`). Wrappers cannot use that route.

`pydantic-core/src/definitions.rs:162-166` adds the new table to the builder:

```rust
pub struct DefinitionsBuilder<T> {
    definitions: Definitions<T>,
    shared_nodes: AHashMap<SharedNodeKey, T>,   // ← new address-keyed table on every build
    use_prebuilt: bool,
}
```

> 🧭 **Alternative:** Before taking on the machinery, measure RSS on at least one real model-heavy codebase that has many same-shape fields per model, not just a generated one. If no such workload shows a gain, drop the mechanism. If only the validator side pays off, keep `nullable`/`default` sharing for validators and leave the serializer commit out. It already brings 107.2MB down to 95.5MB on the synthetic case only, and it doubles the number of builders that must keep a key in sync. Behavior must stay the same: one `Arc` node per build, and nothing kept beyond `finish()`.

---

### 🟠 2 · The share key is a hand-packed copy of the node's fields, written twice

`pydantic-core/src/validators/with_default.rs:149` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

The key restates, as bit shifts, "which fields make two `WithDefaultValidator`s interchangeable". It sits beside the struct rather than coming from it. If someone later adds a field that changes behavior, such as a new `default` schema option, and forgets the matching bit, two different fields will silently share one validator. Nothing ties the struct to the key, so neither the type system nor a reviewer of the struct will catch it.

`pydantic-core/src/validators/with_default.rs:144-151` builds the key:

```rust
let (default_object, default_kind) = match &default {
    DefaultType::None => (None, 0),
    DefaultType::Default(obj) => (Some(obj), 1),
    DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
};
let flags =
    default_kind | (on_error as u32) << 3 | u32::from(validate_default) << 5 | u32::from(copy_default) << 6; // ← manual projection of struct fields
```

The same `DefaultType` → `(object, kind)` encoding is repeated verbatim at `pydantic-core/src/serializers/type_serializers/with_default.rs:37-41`:

```rust
let (default_object, default_kind) = match &default {
    DefaultType::None => (None, 0),
    DefaultType::Default(obj) => (Some(obj), 1),
    DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2), // ← second copy
};
```

> 🧭 **Alternative:** Give `DefaultType` (defined at `pydantic-core/src/validators/with_default.rs:28`) one method that returns its identity, e.g. `fn share_identity(&self) -> (Option<usize>, u8)`, and call it from both builders. Replace the `u32` bit field with a small `#[derive(Hash, Eq)]` struct that holds the behavior fields (`on_error`, `validate_default`, `copy_default`, and the default identity). Ideally build that struct once and store it inside `WithDefaultValidator`, so adding a field to the node automatically changes the key. `SharedNodeKey` can then be generic over that struct instead of a raw `flags: u32`.