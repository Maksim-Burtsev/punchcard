## 🟡 Ship with care.

You can merge this as it is. Neither finding blocks, but both would be cheap to close in this PR: #1 risks a silent behavior bug the next time someone changes these nodes, and #2 is the missing tests that would catch it.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | What makes two `default` nodes interchangeable is written by hand next to the struct and copied between files, and nothing keeps it in sync | `pydantic-core/src/validators/with_default.rs:144` |
| 2 | 🟡 DESIGN | Node sharing ships with no test for when nodes must or must not be shared | `pydantic-core/src/validators/with_default.rs`, `nullable.rs`, `serializers/type_serializers/{with_default,nullable}.rs` |

---

### 🟡 1 · What makes two `default` nodes interchangeable is written by hand next to the struct and copied between files, and nothing keeps it in sync

`pydantic-core/src/validators/with_default.rs:144` · If someone later adds an option to `WithDefaultValidator` and doesn't add it to this key, two fields that differ only in that option will share one node. One of them will then quietly validate with the other's settings.

The cache is only correct while the key covers every field that changes how the node behaves. That list is now written down in two places. The first is the struct, at `pydantic-core/src/validators/with_default.rs:91`:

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

The second is the key the diff builds by hand a few lines below, at `pydantic-core/src/validators/with_default.rs:144`. It packs the same fields into bits:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
        let flags =
            default_kind | (on_error as u32) << 3 | u32::from(validate_default) << 5 | u32::from(copy_default) << 6;  // ← must list every field above
```

The code that turns `DefaultType` into part of the key also appears word for word in the serializer, at `pydantic-core/src/serializers/type_serializers/with_default.rs:37`:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
```

Today the key does cover every field: `name` comes from the inner validator, and `undefined` is a constant. The risk is the next change. The compiler would flag a new `DefaultType` variant, but it says nothing about a new struct field or a new schema option that is left out of `flags`.

> 🔧 **Fix:** Keep what identifies a `default` node next to the data that defines it, so adding a field makes the author decide about the key. The `DefaultType` encoding should exist once and be used by both the validator and the serializer. Nodes that agree on every field must still be shared.

---

### 🟡 2 · Node sharing ships with no test for when nodes must or must not be shared

The diff changes `pydantic-core/src/validators/with_default.rs`, `validators/nullable.rs`, `serializers/type_serializers/with_default.rs` and `serializers/type_serializers/nullable.rs`, and adds no tests. No test in the diff covers these cases:

| Case | Input | Expected |
|---|---|---|
| sharing must not hide a different `validate_default` | one schema with two `default` fields over `str`, both `default=1`, one with `validate_default=True` | the field with `validate_default=True` fails validation when omitted; the other returns `1` |
| sharing must not hide a different `on_error` | two `default` fields over `int`, both `default=0`, one `on_error='default'` and one `on_error='raise'` | given `'x'`, the first returns `0` and the second raises |
| sharing must not hide a different default object | two `default` fields over `str`, `default='a'` and `default='b'` | each omitted field gets its own default, in both validation and `exclude_defaults` serialization |
| `default_factory_takes_data` is part of the key | the same factory object used once with `takes_data=True` and once with `False` | each field calls the factory with its own arguments |
| sharing actually happens | a model with several `Optional[str] = None` fields | they share one node, checked through whatever introspection the suite already uses; this pins the memory win the PR claims |

> 🔧 **Fix:** Each row needs a test that fails if its key component is dropped from `SharedNodeKey`. Existing default and nullable behavior must keep working.

---

Out of scope, but look at this: the GC traversal of a shared `WithDefaultValidator` now visits its `default` and `default_factory` object once for every field that shares the node, even though the node holds only one reference. Expanding definitions through `DefinitionRef` traversal already over-counts the same way. I did not build or run anything for this review: the extension wasn't built in the scratch trees, so every claim above comes from reading the code.
