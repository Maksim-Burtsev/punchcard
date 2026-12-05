## 🟠 Reshape #1 before merge.

Either back the per-build node-sharing cache with a measured gain on a realistic workload, or remove it. If it stays, give the `default` sharing key a single, typed home.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Address-keyed node cache added to the core schema builder with no real-workload gain | `pydantic-core/src/definitions.rs:165` |
| 2 | 🟡 DESIGN NOTE | `default` sharing key is a hand-packed bit projection, copied in two places and kept apart from the node's fields | `pydantic-core/src/validators/with_default.rs:144` |

---

### 🟠 1 · Address-keyed node cache added to the core schema builder with no real-workload gain

`pydantic-core/src/definitions.rs:165` · *Principle:* **Refuse structural degradation bought with unmeasured performance.** Sources: Martin Fowler (*Refactoring*), David Farley (*Modern Software Engineering*).

Every validator and serializer build now goes through a second reuse mechanism inside `DefinitionsBuilder`, and the people who pay for it are future maintainers of every wrapper node. Before this change, sharing in `pydantic-core` came from two places: leaf statics (for example `STRICT_STR_VALIDATOR` at `validators/string.rs:26`) and prebuilt reuse (`validators/mod.rs:544`). Now there is a third, identity-keyed path. Its safety rests on an argument about pointer lifetimes, and its correctness rests on each build site listing every field that changes behaviour in its key.

The builder now holds this map, at `definitions.rs:165`:

```rust
pub struct DefinitionsBuilder<T> {
    definitions: Definitions<T>,
    shared_nodes: AHashMap<SharedNodeKey, T>,   // ← new reuse seam beside `definitions` and prebuilt reuse
    use_prebuilt: bool,
}
```

The only gain in the PR description comes from a synthetic app built for this case (2000 models × 20 identical `Optional[str] = None` fields). On the one real codebase it reports, `google-genai` with 766 models, the description itself says there is "no measurable change". A benchmark shaped to show the gain is not evidence that the gain exists in practice, and the PR admitting the real-world number is zero counts against admission rather than excusing it.

> 🧭 **Alternative:** Delete `SharedNodeKey`, `shared_nodes`, and `get_shared_node`/`set_shared_node`, along with the four call sites in `validators/{nullable,with_default}.rs` and `serializers/type_serializers/{nullable,with_default}.rs`. Bring it back only with RSS or build-time numbers from a real model-heavy application. Build output must stay unchanged: one `nullable`/`default` node per field, with names still derived from the inner node.

---

### 🟡 2 · `default` sharing key is a hand-packed bit projection, copied in two places and kept apart from the node's fields

`pydantic-core/src/validators/with_default.rs:144` · *Principle:* **Treat duplicated knowledge as a defect on sight.** Sources: John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

The answer to "what makes two `default` nodes interchangeable" now lives in a bit-shifted `u32` built separately from the `WithDefaultValidator` struct literal a few lines below. Suppose someone later adds a field that changes behaviour to that struct. The compiler forces them to update the constructor, but nothing tells them to update `flags`, so nodes that differ would quietly share. The `DefaultType` → `(object, kind)` encoding, including the `2 | takes_data << 2` bit layout, also appears in two places.

The validator version is at `validators/with_default.rs:144`:

```rust
let (default_object, default_kind) = match &default {
    DefaultType::None => (None, 0),
    DefaultType::Default(obj) => (Some(obj), 1),
    DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
};
let flags =
    default_kind | (on_error as u32) << 3 | u32::from(validate_default) << 5 | u32::from(copy_default) << 6; // ← fields re-listed by hand
```

`serializers/type_serializers/with_default.rs:37` repeats the same `match` and bit layout to build its key at line 42.

> 🧭 **Alternative:** If the cache survives card 1, put the `DefaultType` key projection in one method next to `DefaultType` in `validators/with_default.rs`; the serializer already imports `DefaultType` from there. Replace the packed `u32` with a typed `#[derive(Hash, Eq)]` config struct (`on_error`, `validate_default`, `copy_default`) that the node itself stores. That way the key and the node's fields are the same thing and cannot drift apart.