## 🟡 Ship with care.

Nothing here blocks the merge. The sharing is sound as written; the risk is in the next edit, because the "fully described by" claim lives in hand-copied keys that nothing checks.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | A new field on a `default` node can be added without updating the share key, and fields that behave differently then get merged without any error | `pydantic-core/src/validators/with_default.rs:144` |
| 2 | 🟡 DESIGN | The cache that decides which nodes get shared has no test | `pydantic-core/src/validators/with_default.rs`, `pydantic-core/src/validators/nullable.rs`, `pydantic-core/src/serializers/type_serializers/{nullable,with_default}.rs` |

---

### 🟡 1 · A new field on a `default` node can be added without updating the share key, and fields that behave differently then get merged without any error

`pydantic-core/src/validators/with_default.rs:144` · Suppose someone later adds a schema option to `WithDefaultValidator` and doesn't add it to `flags`. Two fields that differ only in that option would then share one node, so one of them validates with the other's setting, and no compile error or test catches it.

Today the node's identity is a hand-built copy of its struct. The struct at `pydantic-core/src/validators/with_default.rs:91`:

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

The key built from it a few lines later, at `pydantic-core/src/validators/with_default.rs:144`:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
        let flags =
            default_kind | (on_error as u32) << 3 | u32::from(validate_default) << 5 | u32::from(copy_default) << 6; // ← every behavioral field, copied by hand into bit positions
```

The serializer has a second copy of the `DefaultType` encoding at `pydantic-core/src/serializers/type_serializers/with_default.rs:37`:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
```

I checked the key against today's fields and it is complete: `name` comes from the inner validator, and `undefined` is a singleton. The trouble is that "this node is fully described by X" is stated in a comment, not enforced. The compiler only catches a new `DefaultType` variant, not a new struct field or a bit-layout collision between the two copies.

> 🔧 **Fix:** Derive a `default` node's sharing identity from one source that has to change whenever a behavior-affecting field is added (one definition used by both validator and serializer, rather than two hand-packed bitfields). Today's sharing of identical `Optional[str] = None` fields must keep working.

---

### 🟡 2 · The cache that decides which nodes get shared has no test

The diff changes four builders under `pydantic-core/src/validators/` and `pydantic-core/src/serializers/type_serializers/`, and no test covers either side of the cache's decision:

| Case | Input | Expected |
|---|---|---|
| validators differing only in `validate_default` aren't merged | one model, `a: int = 'x'` and `b: Annotated[int, Field(default='x', validate_default=True)]` | `Model()` fails only on `b`; `a` keeps `'x'` |
| validators differing only in `on_error` aren't merged | two `with_default_schema(int_schema(), default=1)` fields, one with `on_error='default'` | invalid input on that field falls back to `1`, the other field raises |
| a shared `default_factory` with different `takes_data` isn't merged | the same factory object on two fields, `default_factory_takes_data` True on one | only that field's factory gets the validated data |
| identical wrappers really are shared | two `Optional[str] = None` fields in one model | the `nullable` and `default` nodes of both fields are the same node (a Rust unit test on `DefinitionsBuilder`, or a `repr`/identity probe) |

> 🔧 **Fix:** Each "not merged" row needs a test that goes red if the matching field is dropped from the key. The "really shared" row needs a test that goes red if the cache is bypassed.

---

Out of scope, but worth a look: `DefinitionRef::py_gc_traverse` already visits a shared definition once for each ref to it. The shared `default` nodes in this change inherit the same pattern, so a GC-tracked default or factory object is now visited once for every field that shares it, while the node holds only one reference to it.

I traced this by reading the code only. Nothing was built or run: no Rust build or Python test ran in a base or head tree.
