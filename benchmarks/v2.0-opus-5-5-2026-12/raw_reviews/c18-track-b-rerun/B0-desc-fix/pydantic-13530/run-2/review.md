## 🟡 Ship with care.

Nothing here blocks the merge. Sharing nodes this way is safe as written, but two things should ideally be closed in this PR: a hand-written cache key that has to be kept in step with the node's fields, and the lack of any test showing that `default` nodes with different settings stay separate.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The `default` cache key is a hand-copied list of the node's fields, so a new field silently merges different nodes | `pydantic-core/src/validators/with_default.rs:144` |
| 2 | 🟡 DESIGN | Nothing tests that different `default` nodes stay separate | `pydantic-core/src/validators/with_default.rs` |

---

### 🟡 1 · The `default` cache key is a hand-copied list of the node's fields, so a new field silently merges different nodes

`pydantic-core/src/validators/with_default.rs:144` · If someone later adds an option to `WithDefaultValidator` and doesn't add it to this key, two fields that differ only in that option will share one node, and one of them will validate wrongly with no error.

Today the key matches every field of the node. But the only thing keeping it that way is a comment. Here is the key the diff builds in `WithDefaultValidator::build` at `pydantic-core/src/validators/with_default.rs:144`:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
        let flags =
            default_kind | (on_error as u32) << 3 | u32::from(validate_default) << 5 | u32::from(copy_default) << 6;  // ← must list every field below
```

It has to stay in step with the struct at `pydantic-core/src/validators/with_default.rs:91`, and nothing enforces that:

```rust
pub struct WithDefaultValidator {
    default: DefaultType,
    on_error: OnError,
    validator: Arc<CombinedValidator>,
    validate_default: bool,
    copy_default: bool,
```

The same encoding of `DefaultType` into bits is pasted again in `WithDefaultSerializer::build` at `pydantic-core/src/serializers/type_serializers/with_default.rs:37`:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
```

If `DefaultType` gains a variant, both copies have to change. If the validator gains a field, the bit layout has to grow. The compiler only catches the first one (the `match` stops compiling), and missing the second still builds and runs.

> 🔧 **Fix:** The rule for when two `default` nodes count as the same should live in one place, next to the data it describes. Adding a field or a `DefaultType` variant should then either change the key automatically or fail to build. Nodes that really are identical must still be shared.

---

### 🟡 2 · Nothing tests that different `default` nodes stay separate

The diff changes `pydantic-core/src/validators/with_default.rs`, `pydantic-core/src/validators/nullable.rs` and both matching serializers, but adds no tests. None of these cases is covered when the two fields are built in the same schema, which is the only time sharing applies:

| Case | Input | Expected |
|---|---|---|
| Same inner type and default, different `validate_default` | one model: `a: Optional[str] = Field(None, validate_default=True)` next to `b: Optional[str] = None` | `a` still validates its default and `b` still doesn't |
| Same shape, different `on_error` | one `typed_dict` schema with two `default` fields over the same `str` schema, one with `on_error='omit'` and one with `on_error='raise'` | bad input drops the first key and raises for the second |
| One object used as `default` in one field and `default_factory` in another | `f = list`; field `x` with `default=f`, field `y` with `default_factory=f` | `x` defaults to the `list` class itself, `y` defaults to `[]` |
| Unhashable default object reused across fields | the same `[]` object used as `default` on two fields | each validation returns its own copy, and changing one doesn't affect the other |

> 🔧 **Fix:** Each row needs a test that builds both fields in one schema and checks how each behaves on its own. A test is only useful if it fails when its key bit is dropped or its two nodes are merged.
