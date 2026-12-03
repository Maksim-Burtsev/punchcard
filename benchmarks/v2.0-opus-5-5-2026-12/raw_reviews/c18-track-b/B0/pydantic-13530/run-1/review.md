I've finished tracing the share key against every field of both nodes. Here's the review.

## 🟡 Ship with care.

Nothing here blocks the merge. #1 is a structural risk that should be closed in this PR, and #2 is the matching test gap. I couldn't build the Rust extension in this environment, so every claim below comes from reading the code at `HEAD`. I did not run anything.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The share key is a hand-copied projection of the node, so a field added later silently merges nodes that behave differently | `pydantic-core/src/validators/with_default.rs:144` |
| 2 | 🟡 DESIGN | Nothing tests that nodes which differ only in a flag stay separate | `pydantic-core/src/validators/with_default.rs` |

---

### 🟡 1 · The share key is a hand-copied projection of the node, so a field added later silently merges nodes that behave differently

`pydantic-core/src/validators/with_default.rs:144` · If someone later adds a field to `WithDefaultValidator` and forgets to add it to the key, the schema build will reuse one field's validator for another field that should behave differently. Nothing fails at compile time, and there's no error at runtime.

The key's completeness currently relies on a second copy of the struct's field list, packed into a bit field by hand at `pydantic-core/src/validators/with_default.rs:144`:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
        let flags =
            default_kind | (on_error as u32) << 3 | u32::from(validate_default) << 5 | u32::from(copy_default) << 6;  // ← must list every field of the struct below
```

Today it does cover every field that affects behavior. The node it stands in for is defined at `pydantic-core/src/validators/with_default.rs:91`:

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

The encoding of `DefaultType` into a kind and an object is also written a second time, word for word, in the serializer at `pydantic-core/src/serializers/type_serializers/with_default.rs:37`:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
```

Any new `DefaultType` variant, `OnError` arm or schema flag now has to be added in three places: the struct, the validator's key and the serializer's key. If one is missed, fields are merged incorrectly across the whole build, and the mistake only shows up as wrong validation on some other field.

> 🔧 **Fix:** Derive the key from the same definition as the node's fields, so a new field can't be left out of it without a compile error. Keep one encoding of `DefaultType`, shared by the validator and the serializer. Sharing for `Optional[str] = None` must still work.

---

### 🟡 2 · Nothing tests that nodes which differ only in a flag stay separate

The PR changes `pydantic-core/src/validators/with_default.rs`, `pydantic-core/src/validators/nullable.rs` and the two matching serializers, and adds no tests. The existing tests in `tests/validators/test_with_default.py` build one `default` node per schema, so none of them puts two nodes that could collide into the same build.

| Case | Input | Expected |
|---|---|---|
| Same inner and default, different `validate_default` | One `typed_dict_schema` with fields `a` and `b`, each `with_default_schema(int_schema(), default='x')`; `a` has `validate_default=True` | Validating `{}` raises an error for `a`, and `b` comes back as `'x'` |
| Same inner and default, different `on_error` | Two fields over `int_schema()` with `default=0`; one has `on_error='default'`, the other `on_error='raise'` | Given input `{'a': 'bad', 'b': 'bad'}`, `a` becomes `0` and `b` raises |
| `default` vs `default_factory` with the same callable | `default=f` on one field, `default_factory=f` on the other | One field returns `f` itself, the other returns `f()` |
| `default_factory_takes_data` differs | The same factory used once with `default_factory_takes_data=True` and once without | Each field calls the factory with its own signature |
| The serializer is shared but `exclude_defaults` stays per default | Two fields over `str_schema()`, with defaults `'a'` and `'b'` | `to_python({'x': 'a', 'y': 'a'}, exclude_defaults=True)` drops only `x` |

> 🔧 **Fix:** Add a test for each row, so that dropping a component from either key turns it red. The existing single-field tests for `with_default` and `nullable` must keep passing.
