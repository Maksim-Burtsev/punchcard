## 🟡 Ship with care.

Nothing here blocks the merge. #1 is worth fixing in this PR because nothing will warn the next person who adds a field to the `default` node, and #2 is the test that would catch it if they forget.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The rule for when two `default` nodes are interchangeable is written out by hand, twice, away from the structs it describes | `pydantic-core/src/validators/with_default.rs:144` |
| 2 | 🟡 DESIGN | Node sharing has no test that tells nodes apart | `pydantic-core/src/validators/with_default.rs`, `pydantic-core/src/serializers/type_serializers/with_default.rs`, `nullable.rs` (both) |

---

### 🟡 1 · The rule for when two `default` nodes are interchangeable is written out by hand, twice, away from the structs it describes

`pydantic-core/src/validators/with_default.rs:144` · Suppose someone later adds a field to `WithDefaultValidator`, such as a new schema option, and forgets to add it to the cache key. Two fields that differ only in that option would then silently share one node. One field would validate with the other's behaviour, and the compiler would not complain.

The key is packed by hand from the struct's fields in `WithDefaultValidator::build` at `pydantic-core/src/validators/with_default.rs:144`:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
        let flags =
            default_kind | (on_error as u32) << 3 | u32::from(validate_default) << 5 | u32::from(copy_default) << 6;
        let key = SharedNodeKey::new(Self::EXPECTED_TYPE, &validator, default_object, flags);
```

The struct it has to mirror is defined separately, at `pydantic-core/src/validators/with_default.rs:91`. A new field there must be set in the constructor, so the compiler forces that. Nothing forces it into `flags`:

```rust
pub struct WithDefaultValidator {
    default: DefaultType,
    on_error: OnError,
    validator: Arc<CombinedValidator>,
    validate_default: bool,
    copy_default: bool,  // ← a new field here compiles fine and never reaches `flags`
```

The serializer has its own copy of the same `DefaultType` → `(object, kind)` encoding, at `pydantic-core/src/serializers/type_serializers/with_default.rs:37`:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
```

Today the key does cover every field of both structs, and the bits don't overlap. The problem is what the next change costs: the equivalence rule now lives in three places (the struct, the validator's key and the serializer's copy), with nothing linking them.

> 🔧 **Fix:** Put the description of what makes a `default` node equivalent in one place, next to `DefaultType` and the node structs. Adding a field or a `DefaultType` variant should then fail to compile until the key handles it. Nodes that agree on every field should still be shared.

---

### 🟡 2 · Node sharing has no test that tells nodes apart

The change touches `pydantic-core/src/validators/{nullable,with_default}.rs` and `pydantic-core/src/serializers/type_serializers/{nullable,with_default}.rs`, and adds no tests. The new cache-hit path is only correct if the key separates every pair of nodes that behave differently. `int` and `str` are shared static validators, and the default object is compared by identity, so all of the inputs below hit the cache in a single build. None of these cases is covered by a test in the diff:

| Case | Input | Expected |
|---|---|---|
| `on_error` differs | one `typed_dict` schema with two `default` fields over `int_schema()`, the same default object, one `on_error='omit'` and one `'raise'`, both given `'x'` | the first field is omitted; the second raises `int_parsing` |
| `validate_default` differs | two `default` fields over `int_schema()`, the same default `'x'`, `validate_default=True` on only one | validating `{}` raises for the first field only |
| `default_factory_takes_data` differs | two fields with the same factory object, `takes_data` true on only one | each factory is called with its own signature |
| serializer `default` differs | two `default` fields over `str_schema()`, defaults `'a'` and `'b'`, dumped with `exclude_defaults=True` and both values `'a'` | only the first field is excluded |
| sharing actually happens | two `Optional[str] = None` fields in one schema | still validate and serialize correctly; ideally also a check that the wrapper nodes are shared, which is the memory claim the PR rests on |

> 🔧 **Fix:** Each row needs a test that goes red if any field is dropped from its node's key. Existing `with_default` and `nullable` tests should keep passing.

---

I also checked these, and they hold:
- The address-as-key reasoning is sound. Each cached value holds a strong reference to the inner node and the default object, and `DefinitionsBuilder::finish(self)` drops the cache when the build ends.
- No code in `src` uses `Arc::ptr_eq`, `get_mut`, `strong_count` or `make_mut` on validator or serializer nodes, so nothing relies on wrapper nodes being unique.

I couldn't build pydantic-core here, so I didn't run any code. Everything above comes from reading `722ac59`.
