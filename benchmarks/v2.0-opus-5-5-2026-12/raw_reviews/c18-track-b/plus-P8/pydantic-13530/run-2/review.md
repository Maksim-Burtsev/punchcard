## 🟡 Ship with care.

Nothing here blocks the merge, and I found no wrong sharing in the current code. Both findings are about keeping the new cache correct over time: the cache key is a hand-copied list of the node's fields, and no test checks that the cache shares nodes or keeps different nodes apart.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The cache key is a hand-kept copy of `WithDefaultValidator`'s fields, so a new field silently merges distinct nodes | `pydantic-core/src/validators/with_default.rs:91` |
| 2 | 🟡 DESIGN | Node sharing ships with no test that shares or refuses to share | `pydantic-core/src/validators/with_default.rs`, `nullable.rs`, `serializers/type_serializers/{with_default,nullable}.rs` |

---

### 🟡 1 · The cache key is a hand-kept copy of `WithDefaultValidator`'s fields, so a new field silently merges distinct nodes

`pydantic-core/src/validators/with_default.rs:91` · The next person to add a field to the `default` validator will get a schema where two fields that differ only in that new field share one node, with no compiler error and no failing test.

Sharing is correct only while the key names every field that affects behaviour. Those fields are declared in the struct at `pydantic-core/src/validators/with_default.rs:91`:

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

A few lines further down, at `pydantic-core/src/validators/with_default.rs:144`, the key lists the same fields again by hand, as bits packed at fixed shifts:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
        let flags =
            default_kind | (on_error as u32) << 3 | u32::from(validate_default) << 5 | u32::from(copy_default) << 6;  // ← must list every behavioural field
```

The serializer has its own copy of the same `DefaultType` encoding, at `pydantic-core/src/serializers/type_serializers/with_default.rs:37`:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
```

Today the two copies match: the bits don't overlap, and each field the validator reads is either in the key or derived from something in it (`name`, `undefined`). The catch is that a new config flag added to `WithDefaultValidator` compiles and passes every existing test without ever reaching the key. A new `DefaultType` variant would at least be caught by the exhaustive `match`, but the bit layout would still need updating by hand in two files.

> 🔧 **Fix:** Define a node's sharing identity in one place, next to its fields. Adding a behavioural field should then fail to compile or fail a test until the identity includes it, and the validator and serializer should take the `DefaultType` encoding from a single source. Nodes with identical fields must still share.

---

### 🟡 2 · Node sharing ships with no test that shares or refuses to share

The four builders in `validators/with_default.rs`, `validators/nullable.rs`, `serializers/type_serializers/with_default.rs` and `serializers/type_serializers/nullable.rs` now return cached nodes, and no test in the diff covers these cases:

| Case | Input | Expected |
|---|---|---|
| Same default and inner validator, different `validate_default` | Two fields, both `with_default_schema(str_schema(), default=X)` with the same object `X`, one with `validate_default=True` | Only the `validate_default=True` field validates `X`. With a non-str `X`, that field raises and the other accepts. |
| Same default, different `on_error` | Two `with_default_schema(int_schema(), default=1)` fields, one `on_error='default'`, one `on_error='raise'` | Invalid input falls back to `1` on the first field and raises on the second |
| Same factory, different `default_factory_takes_data` | One factory object used by two fields, one with `default_factory_takes_data=True` | The first field calls the factory with the validated data; the second calls it with no arguments |
| Validator and serializer sharing | A model with 2+ `nullable(str)` fields that have `default=None` | Validation and `to_python`/`to_json` of each field behave exactly as when only one field exists; serializer `exclude_defaults` still drops each field set to `None` |

> 🔧 **Fix:** Each row needs a test that goes red if the key drops the field it varies. The existing `with_default` and `nullable` tests must keep passing.

---

Out of scope: none. The serializer recursion guard is keyed on the definition id, not the node's address, so sharing nodes doesn't affect it. I traced this by reading the code; I didn't build or run the Rust extension.
