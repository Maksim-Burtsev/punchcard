## 🟠 Reshape #1 before merge.

The cache is in the right place: it lives on the builder, only lasts for one build, and has no global state. Before merge, move the "when are two nodes the same" rule next to the struct it describes, and record evidence from a real workload for note #2.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | The sharing key is a hand-copied, bit-packed list of the node's fields that is not tied to the struct | `pydantic-core/src/validators/with_default.rs:149` |
| 2 | 🟡 DESIGN NOTE | The only measured gain comes from a synthetic benchmark; the one realistic codebase showed no change | `pydantic-core/src/definitions.rs:165` |

---

### 🟠 1 · The sharing key is a hand-copied, bit-packed list of the node's fields that is not tied to the struct

`pydantic-core/src/validators/with_default.rs:149` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

The rule for when two `default` nodes are interchangeable now has a second home, separate from `WithDefaultValidator`'s fields. If someone adds a field to that struct later and forgets to add it to the key, two different nodes will share one instance. Nothing fails to compile and nothing warns; validation for one field just quietly picks up another field's settings. Here is the struct at `with_default.rs:91`:

```rust
pub struct WithDefaultValidator {
    default: DefaultType,
    on_error: OnError,
    validator: Arc<CombinedValidator>,
    validate_default: bool,
    copy_default: bool,
    name: String,
    undefined: Py<PyAny>,
}
```

And here is its separate copy as magic bit shifts, at `with_default.rs:144-151`:

```rust
let (default_object, default_kind) = match &default {
    DefaultType::None => (None, 0),
    DefaultType::Default(obj) => (Some(obj), 1),
    DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),   // ← copied verbatim in serializers/type_serializers/with_default.rs:37-41
};
let flags =
    default_kind | (on_error as u32) << 3 | u32::from(validate_default) << 5 | u32::from(copy_default) << 6;  // ← hand-picked field list
```

The `DefaultType` → `(object, kind)` match appears word for word in `serializers/type_serializers/with_default.rs:37-41`, so there are two copies of the encoding that have to stay in sync.

> 🧭 **Alternative:** Delete the `u32` bit-packing. Give the struct a method like `WithDefaultValidator::share_key(&self)` that destructures every field (`let Self { default, on_error, validator, validate_default, copy_default, name: _, undefined: _ } = self;`), so adding a field is a compile error until someone decides whether it belongs in the key. Have the key carry those values as typed fields rather than shifted bits. Put the `DefaultType` part in one `DefaultType::share_key()` method in `validators/with_default.rs` and use it from both the validator and the serializer. Either build the node first and look it up by that key, or keep the early lookup but take the key from the same destructuring helper. Sharing itself stays as it is.

---

### 🟡 2 · The only measured gain comes from a synthetic benchmark; the one realistic codebase showed no change

`pydantic-core/src/definitions.rs:165` · *Principle:* **Refuse structural degradation bought with unmeasured performance** — Martin Fowler (*Refactoring*), David Farley (*Modern Software Engineering*).

The PR's own numbers show −21% RSS on a synthetic setup: 2000 models × 20 `Optional[str] = None` fields. On `google-genai`, the one real codebase measured, there is "no measurable change". So the data supports the cache only for a field layout picked to suit it. The cache can only hit when two wrappers in the same build hold the same inner `Arc`. In practice that means the inner node is one of the shared leaf singletons, such as `string.rs:34`:

```rust
static LAX_STR_VALIDATOR: LazyLock<Arc<CombinedValidator>> = LazyLock::new(|| {
```

Here is the new cache that relies on that identity (`definitions.rs:165`):

```rust
shared_nodes: AHashMap<SharedNodeKey, T>,   // ← keyed by Arc address; hits only when the inner node is already a shared singleton
```

The cost is identity coupling: correctness depends on the reasoning about address reuse, and the payoff depends on which leaf builders happen to return singletons. It stays a note because the cache only lives for one build and is cheap to delete.

> 🧭 **Alternative:** Before merging, measure a second real model-heavy codebase that isn't `google-genai`. If it also shows nothing, drop the serializer half, which accounts for about 12MB of the 26MB saved, and keep the smallest version that the data supports.