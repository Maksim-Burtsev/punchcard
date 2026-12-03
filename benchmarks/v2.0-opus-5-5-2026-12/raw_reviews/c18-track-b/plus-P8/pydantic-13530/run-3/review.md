## 🟡 Ship with care.

Nothing here blocks the merge. #1 is a maintenance trap in how the cache key is built, and #2 is the missing test coverage for that key. Both are worth fixing in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The `default` cache key is a hand-copied list of the node's fields, and a new field will silently merge different fields | `pydantic-core/src/validators/with_default.rs:144` |
| 2 | 🟡 DESIGN | No test proves that differing `default` and `nullable` nodes stay apart within one build | `pydantic-core/src/validators/with_default.rs` |

---

### 🟡 1 · The `default` cache key is a hand-copied list of the node's fields, and a new field will silently merge different fields

`pydantic-core/src/validators/with_default.rs:144` · If someone later adds a behavior field to `WithDefaultValidator` and doesn't also add it to the key, two fields that differ only in that setting share one node. One of them then validates with the other's behavior, and nothing fails to compile.

The node's behavior is defined by the struct at `pydantic-core/src/validators/with_default.rs:90`:

```rust
#[derive(Debug)]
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

The diff writes a second, separate account of the same facts as a hand-packed bit field, at `pydantic-core/src/validators/with_default.rs:144`:

```rust
let (default_object, default_kind) = match &default {
    DefaultType::None => (None, 0),
    DefaultType::Default(obj) => (Some(obj), 1),
    DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
};
let flags =
    default_kind | (on_error as u32) << 3 | u32::from(validate_default) << 5 | u32::from(copy_default) << 6;   // ← must list every field that changes behavior
```

Today the two accounts agree. `name` and `undefined` are derived or constant, and I checked every key the validator reads. The next change is the risky one: `WithDefaultSchema` already declares a `strict` key that this validator ignores today, and honoring it means adding a field the key also has to cover. Nothing ties the key to the struct. The comment above it says the node is "fully described by … these few flags", but the compiler doesn't check that. The serializer repeats the same `DefaultType` encoding at `pydantic-core/src/serializers/type_serializers/with_default.rs:37`, so there are now two copies of that knowledge to keep in sync.

> 🔧 **Fix:** Adding a behavior field to a shared node should fail to compile, or fail a test, until the cache key accounts for it. The `DefaultType`-to-key encoding should live in one place that both the validator and the serializer use. Nodes that really are identical must still be shared.

---

### 🟡 2 · No test proves that differing `default` and `nullable` nodes stay apart within one build

`pydantic-core/src/validators/with_default.rs`, `src/validators/nullable.rs` and both serializer builders change, and the diff adds no tests. The existing tests build one `default` node per schema, so none of them can catch two different nodes being merged within one build:

| Case | Input | Expected |
|---|---|---|
| differing `validate_default` | one schema with two fields over the same `str_schema()` and the same default object `1`, one with `validate_default=True` | only the `validate_default` field raises on missing input |
| differing `on_error` | two fields over the same `int_schema()`, `on_error='omit'` and `on_error='raise'`, given invalid input | one field is omitted, the other raises |
| same factory, differing `default_factory_takes_data` | two fields that share one factory callable, with `takes_data` `True` and `False` | each field calls the factory with its own signature |
| serializer default comparison | two fields over the same inner serializer with defaults `None` and `0`, serialized with `exclude_defaults=True` | each field is excluded only when it equals its own default |

> 🔧 **Fix:** Each row needs a test that builds both nodes in one `SchemaValidator` or `SchemaSerializer` and fails if they are merged. Structurally identical nodes must still be shared.

---

I couldn't build pydantic-core in this environment, so I ran no tests or experiments. Everything above comes from reading the code: the address-based keys, how the serializer handles the `serialization` key before this builder runs, and the absence of any code that uses node identity (`Arc::get_mut`/`make_mut`, pointer-keyed recursion guards).
