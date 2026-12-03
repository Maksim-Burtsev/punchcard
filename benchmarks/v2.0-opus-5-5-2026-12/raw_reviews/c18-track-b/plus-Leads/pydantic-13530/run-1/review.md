## 🟠 Ship after #1.

Fix #1 before merge: a shared `default` node now reports its default or factory object to Python's garbage collector once per field that uses it, even though it holds only one reference. #2 and #3 can land in this PR or a follow-up.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Shared `default` nodes over-report their Python references to the GC | `pydantic-core/src/validators/with_default.rs:173` |
| 2 | 🟡 DESIGN | The sharing key is a hand-kept copy of the node's fields, written twice | `pydantic-core/src/validators/with_default.rs:144` |
| 3 | 🟡 DESIGN | Node sharing ships with no test | `pydantic-core/src/validators/with_default.rs`, `nullable.rs`, `serializers/type_serializers/*.rs` |

---

### 🔴 1 · Shared `default` nodes over-report their Python references to the GC

`pydantic-core/src/validators/with_default.rs:173` · When two fields share one `default` node, the GC walk visits its default or factory object once per field, but the node holds only one reference to it.

The node's GC traversal is unchanged. It visits its own `default` object every time the walk reaches it:

```rust
impl_py_gc_traverse!(WithDefaultValidator { default, validator });
```

The walk reaches the node once per field, because `Field` traverses its `Arc` and the blanket `Arc<T>` impl at `pydantic-core/src/py_gc.rs:53` recurses without checking whether it has been there before:

```rust
impl<T: PyGcTraverse> PyGcTraverse for Arc<T> {
    fn py_gc_traverse(&self, visit: &PyVisit<'_>) -> Result<(), PyTraverseError> {
        T::py_gc_traverse(self, visit)   // ← a node shared by N fields is visited N times
    }
}
```

Before this change, the only nodes reached from several places were Py-free leaf statics. The one node type that is meant to be shared, the definition reference at `pydantic-core/src/validators/definitions.rs:72`, deliberately visits nothing, because its target is traversed once by its owner:

```rust
impl_py_gc_traverse!(DefinitionRefValidator {});
```

Here is a concrete case: `a: int = Field(default_factory=make)` and `b: int = Field(default_factory=make)` in one model. `int` is a shared static, so the key matches and both fields get the same node. CPython's `subtract_refs` then subtracts two references from `make` when only one exists. On a debug interpreter, this fails the "refcount is too small" assertion and aborts. On release builds, the reachability count for that object is wrong. The same applies to `WithDefaultSerializer { default, serializer }` at `pydantic-core/src/serializers/type_serializers/with_default.rs:53`. I traced this by reading the code. The extension isn't built here, and I didn't run it.

> 🔧 **Fix:** each Python object held by a shared node is visited exactly once per strong reference it holds, however many parents point to the node. The GC tests in `tests/test_garbage_collection.py` should still collect validators and serializers that take part in a cycle.

---

### 🟡 2 · The sharing key is a hand-kept copy of the node's fields, written twice

`pydantic-core/src/validators/with_default.rs:144` · If someone adds a field to `DefaultType` or `WithDefaultValidator` and doesn't extend this projection, two different nodes get merged without any error, and one field silently behaves like the other.

The validator turns its fields into a bit-packed key, separate from the struct the key is supposed to describe:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
        let flags =
            default_kind | (on_error as u32) << 3 | u32::from(validate_default) << 5 | u32::from(copy_default) << 6;
```

The serializer repeats the same `DefaultType` mapping at `pydantic-core/src/serializers/type_serializers/with_default.rs:37`:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
```

An exhaustive `match` catches a new variant. It does not catch a new field on an existing variant, or a new field on the validator struct. Either one compiles, and nodes that should be distinct get merged.

> 🔧 **Fix:** the "what makes two nodes interchangeable" logic lives in one place next to the type it describes, and adding a field there forces a decision about the key. Fields that differ only in default, factory, `on_error`, `validate_default` or `copy_default` must still get distinct nodes.

---

### 🟡 3 · Node sharing ships with no test

`pydantic-core/src/validators/with_default.rs`, `validators/nullable.rs`, `serializers/type_serializers/with_default.rs` and `serializers/type_serializers/nullable.rs` change behavior, and no test in the diff reaches these cases:

| Case | Input | Expected |
|---|---|---|
| Same inner validator, different `on_error` | two `int` fields with the same default, one `on_error='omit'`, one `'raise'`, both given bad input | one field is omitted and the other raises |
| Same inner validator, different `validate_default` | two `int` fields with default `'x'`, only one with `validate_default=True` | only that field raises on an empty input |
| Same inner validator, different default objects | `a: Optional[str] = None`, `b: Optional[str] = 'z'` | the defaults come back as `None` and `'z'` |
| Factory with and without `takes_data` | the same factory object, used once with `default_factory_takes_data` and once without | each field calls the factory with the right arguments |
| Serializer sharing with `exclude_defaults` | two `Optional[str]` fields with different defaults | `exclude_defaults=True` drops each field only when it equals its own default |

> 🔧 **Fix:** each row has a test that fails if the key drops the distinguishing input. Existing default and nullable validation and serialization behavior stays the same.
