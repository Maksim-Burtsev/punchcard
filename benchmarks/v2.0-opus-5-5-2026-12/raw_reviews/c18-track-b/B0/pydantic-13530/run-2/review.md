## 🟡 Ship with care.

Nothing here blocks the merge. Both findings are about making sure a key mismatch can't silently merge two different field nodes, and both should ideally be closed in this PR. I traced the code by reading only: the tree has no compiled `pydantic-core` and no environment, so nothing was executed.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The sharing key is a hand-kept second copy of each wrapper's fields, so the next field added can silently merge differently configured nodes | `pydantic-core/src/validators/with_default.rs:144` |
| 2 | 🟡 DESIGN | The new node sharing has no test | `pydantic-core/src/validators/with_default.rs`, `nullable.rs`, `serializers/type_serializers/{with_default,nullable}.rs` |

---

### 🟡 1 · The sharing key is a hand-kept second copy of each wrapper's fields, so the next field added can silently merge differently configured nodes

`pydantic-core/src/validators/with_default.rs:144` · When someone later adds a setting to `WithDefaultValidator` or `WithDefaultSerializer` and doesn't also add it to the bit-packed key, two fields with different settings will share one node. Whichever field is built first decides the behaviour for both, and nothing reports an error.

The struct's fields are the real description of what the node does, at `pydantic-core/src/validators/with_default.rs:91`:

```rust
pub struct WithDefaultValidator {
    default: DefaultType,
    on_error: OnError,
    validator: Arc<CombinedValidator>,
    validate_default: bool,
    copy_default: bool,
```

The diff writes that list out a second time, by hand, as bit positions in the key at `pydantic-core/src/validators/with_default.rs:144`:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
        let flags =
            default_kind | (on_error as u32) << 3 | u32::from(validate_default) << 5 | u32::from(copy_default) << 6;  // ← must list every field, by hand
```

The `DefaultType` → bits encoding is also copied word for word into the serializer at `pydantic-core/src/serializers/type_serializers/with_default.rs:37`:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
```

Today the key does cover every field the build reads. The risk is how easily they can drift apart: `None` is a singleton and leaf validators like `str` are shared statics. That means real fields routinely produce keys that differ *only* in the flag bits. A flag that's missing from the key therefore causes a collision in exactly the common `Optional[x] = None` case this PR targets. The compiler can't catch a field that is missing from the key, and (see #2) no test does either.

> 🔧 **Fix:** derive the key and the node's configuration from one place, so adding a field to a wrapper can't compile or pass tests until the key covers it. The `DefaultType` part of the key should be defined once and used by both the validator and the serializer.

---

### 🟡 2 · The new node sharing has no test

The diff changes `validators/with_default.rs`, `validators/nullable.rs`, `serializers/type_serializers/with_default.rs` and `serializers/type_serializers/nullable.rs`, and adds no test at all. None of the following cases is pinned:

| Case | Input | Expected |
|---|---|---|
| `default` nodes that differ only in `validate_default` | two fields `Optional[int] = None` in one model, one with `validate_default=True`, one without | each field validates (or skips validating) its own default; building the fields in the other order gives the same result |
| `default` nodes that differ only in `on_error` | two `default` schemas over the same `int_schema()`, `on_error='raise'` vs `'omit'`, both with default `None` | invalid input raises for the first field and is omitted for the second |
| factory vs. value with the same object | `default=f` on one field, `default_factory=f` on another, same inner schema | one returns `f` itself and the other returns `f()` |
| `default_factory_takes_data` differs | same factory object, `takes_data` True vs False | each node calls the factory with its own arity |
| serializer `exclude_defaults` with shared nodes | two fields sharing an inner serializer, defaults `None` and `0` | `model_dump(exclude_defaults=True)` drops each field only when it equals its *own* default |
| nodes really are shared | many `Optional[str] = None` fields in one build | validation and serialization results match the unshared behaviour, including error `loc`s and `title`s |

> 🔧 **Fix:** add a test for each row that fails if the sharing key ignores the distinguishing input. The existing `test_with_default.py` and nullable tests must keep passing.
