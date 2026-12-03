## 🟡 Ship with care.

Nothing here blocks the merge. Today the sharing is sound because each cache key covers every field of its node. That is guaranteed only by hand, though, and no test would catch a key that stops covering a field. Close #1 and #2 in this PR if you can.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | Nothing ties the cache key to the struct fields, so a new field silently merges distinct nodes | `pydantic-core/src/validators/with_default.rs:144` |
| 2 | 🟡 DESIGN | Nothing tests that the cache keeps different `default` nodes apart | `pydantic-core/src/validators/with_default.rs` |

---

### 🟡 1 · Nothing ties the cache key to the struct fields, so a new field silently merges distinct nodes

`pydantic-core/src/validators/with_default.rs:144` · The next person to add a field to `WithDefaultValidator` or `WithDefaultSerializer` and forget the key will get two different nodes merged into one, with no compiler error.

The validator packs its key into a `u32` built by hand:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
        let flags =
            default_kind | (on_error as u32) << 3 | u32::from(validate_default) << 5 | u32::from(copy_default) << 6;   // ← one bit layout per field, kept in sync by hand
```

The field list that key has to cover lives separately, in the struct at `pydantic-core/src/validators/with_default.rs:91`:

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

The serializer has its own copy of the same mapping from `DefaultType` to key bits, at `pydantic-core/src/serializers/type_serializers/with_default.rs:37`:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
```

I checked every field: today the key covers all of them. The exhaustive `match` will catch a new `DefaultType` variant at compile time, but nothing catches a new struct field. Nothing catches a new build-time flag either: whatever the build reads from the schema or config into the node has to be added to this key, or a field that sets it starts reusing a node that doesn't. A `DefaultType` with no default gets the same key as an empty slot, so the mistake causes no error and no crash. It shows up as a field that validates or serializes with another field's settings.

> 🔧 **Fix:** Make the key complete by construction: adding a field to either `default` node struct must fail to build until the key accounts for it, and both files must share one mapping from a default to its key. Nodes that agree on every field must still be shared.

---

### 🟡 2 · Nothing tests that the cache keeps different `default` nodes apart

`pydantic-core/src/validators/with_default.rs`, `pydantic-core/src/validators/nullable.rs` and both serializer wrappers change, and the diff adds no tests. Any schema with two `Optional[str] = None` fields already reaches the cache-hit path. What no test checks is that nodes which must stay separate do. Leaf validators like `int` and `str` are shared statics (`STRICT_INT_VALIDATOR`, `LAX_STR_VALIDATOR`), so two fields with the same inner type always produce the same inner address. Each row below therefore differs only in what the key has to separate:

| Case | Input | Expected |
|---|---|---|
| `on_error` differs | one schema with two fields `with_default(int_schema(), default=1)`, one `on_error='omit'` and one `on_error='raise'` | invalid input is omitted for the first field and raises for the second |
| `validate_default` differs | two fields `with_default(int_schema(), default='x')`, only one with `validate_default=True` | only that field raises on the default |
| default and factory use the same callable | `default=f` on one field, `default_factory=f` on another | the first gets `f` itself and the second gets `f()` |
| `default_factory` takes data on one field only | the same factory object, with `default_factory_takes_data` true on one field and false on the other | each field calls the factory with its own arity |
| serializer default differs | two fields `with_default(int_schema(), default=0)` and `default=1`, dumped with `exclude_defaults=True` | each field is excluded only when the value matches its own default |

> 🔧 **Fix:** Each row needs a test that goes red if the key drops the field that row varies. Existing tests with many `Optional[...] = None` fields must keep passing.
