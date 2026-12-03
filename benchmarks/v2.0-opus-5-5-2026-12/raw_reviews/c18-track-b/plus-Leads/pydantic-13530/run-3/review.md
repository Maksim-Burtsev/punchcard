## 🟡 Ship with care.

Nothing here blocks. The node sharing is sound as built: the key covers every field the shared nodes hold, and the cache is dropped in `finish()`. However, the key repeats the node's fields by hand, and the diff adds no test that would catch it if two different fields ended up sharing one node. Close both in this PR if you can.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The cache key restates the node's fields by hand, so the next field added to the node silently shares nodes that differ | `pydantic-core/src/validators/with_default.rs:144` |
| 2 | 🟡 DESIGN | Node sharing ships without a test that two different `default` nodes stay separate | `pydantic-core/src/validators/with_default.rs`, `nullable.rs`, `serializers/type_serializers/{with_default,nullable}.rs` |

---

### 🟡 1 · The cache key restates the node's fields by hand, so the next field added to the node silently shares nodes that differ

`pydantic-core/src/validators/with_default.rs:144` · If someone later adds a field to `WithDefaultValidator` and doesn't also add it to the hand-built key, two fields that differ in that setting will share one node. One of them will then validate with the other's behavior, and nothing will fail at compile time or in the current tests.

The sharing is only correct while the key covers everything the node stores. Today that list lives in two places. The first is the struct at `pydantic-core/src/validators/with_default.rs:91`:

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

The second is the key, packed by hand from those same fields a few lines below, at `pydantic-core/src/validators/with_default.rs:144`:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
        let flags =
            default_kind | (on_error as u32) << 3 | u32::from(validate_default) << 5 | u32::from(copy_default) << 6;  // ← must list every field above, by bit position
```

The serializer copies the mapping from `DefaultType` to the key word for word, at `pydantic-core/src/serializers/type_serializers/with_default.rs:37`:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
```

A new `DefaultType` variant would trigger a compile error in both matches. A new field on the struct, or a new key read from the `default` schema, would trigger nothing.

> 🔧 **Fix:** Build the key in one place, right next to the data it describes, so that adding a field to the node or a variant to `DefaultType` forces the key to change too. Nodes that are identical today must still share.

---

### 🟡 2 · Node sharing ships without a test that two different `default` nodes stay separate

`pydantic-core/src/validators/with_default.rs`, `nullable.rs` and `serializers/type_serializers/{with_default,nullable}.rs` change, and the diff adds no tests. These cases are not covered:

| Case | Input | Expected |
|---|---|---|
| Same inner validator and default, different `validate_default` | Model with `a: int = 'x'` using `validate_default=True` and `b: int = 'x'` without it | Validating `{}` raises for `a` only, and `b == 'x'` |
| Same inner validator and default, different `on_error` | Two `default` fields over `int` with default `0`, one `on_error='default'` and one `on_error='raise'`, both given `'bad'` | The first comes back as `0`, the second raises |
| Same factory, different `takes_data` | Two fields using one factory object, one with `default_factory_takes_data=True` | Each calls the factory with its own arguments |
| Same inner serializer, different defaults, with `exclude_defaults=True` | `a: Optional[str] = None`, `b: Optional[str] = 'x'`, dumped as `a=None, b=None` | `a` is left out and `b` is kept |
| Shared `nullable` and `default` nodes on the common path | 20 fields of `Optional[str] = None` in one model | Each field validates and serializes on its own, both `None` and values |

> 🔧 **Fix:** Each row needs a test that goes red if two nodes with different settings are wrongly merged. The existing default and nullable tests must keep passing.

---

I reviewed this by reading the code only. The repository has no built `pydantic-core` extension, and these cases need it, so I didn't run any of them. The scratch worktrees are removed, and nothing was posted.
