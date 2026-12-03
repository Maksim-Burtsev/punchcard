## 🟠 Ship after #1.

#1 must be fixed before merge. Sharing a `default` node makes Python's garbage collector see the default object once for each field that points to the node, even though the node holds only one reference to it. #2 and #3 can land in this PR or follow soon after.

The scratch build could not run here: `pyo3 0.29.0` isn't in the offline cargo cache. So every claim below was traced by reading the code at `722ac59`; none was executed.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | A shared `default` node shows the GC its default object once per parent, but holds one reference | `pydantic-core/src/validators/with_default.rs:173` |
| 2 | 🟡 DESIGN | What makes two `default` nodes equivalent is written by hand beside the struct, twice | `pydantic-core/src/validators/with_default.rs:144` |
| 3 | 🟡 DESIGN | None of the key's "don't share" components has a test | `pydantic-core/src/validators/with_default.rs` |

---

### 🔴 1 · A shared `default` node shows the GC its default object once per parent, but holds one reference

`pydantic-core/src/validators/with_default.rs:173` · Once N fields share one `default` node, CPython's collector undercounts that node's `default` / `default_factory` object by N−1. A debug interpreter aborts with "refcount is too small". A release build can wrongly clear a live object, or leak a model/validator cycle.

The node's traversal still visits the default object it owns exactly once:

```rust
impl_py_gc_traverse!(WithDefaultValidator { default, validator });
```

But every parent walks into the node through an `Arc` that forwards without deduplicating, at `pydantic-core/src/py_gc.rs:53`:

```rust
impl<T: PyGcTraverse> PyGcTraverse for Arc<T> {
    fn py_gc_traverse(&self, visit: &PyVisit<'_>) -> Result<(), PyTraverseError> {
        T::py_gc_traverse(self, visit)   // ← no "already visited"; each parent re-enters the shared node
    }
```

Each field reaches the node this way, through `Field`'s traversal at `pydantic-core/src/validators/model_fields.rs:36`:

```rust
impl_py_gc_traverse!(Field { validator });
```

**Before this change:** each field built its own `default` node holding its own counted reference, so the number of visits matched the number of references. The house pattern for shared nodes points the other way: `DefinitionRefValidator` traverses `{}` so that a shared definition is visited only once, at the top.

**When the cache hits:** whenever the inner node is a static singleton (`str`, `int`, `bool`, `any`, and others). So two `str` fields using the same user-defined `default_factory` function share a node. So do two `Any` fields with the same sentinel instance. Functions and instances are GC-tracked.

`WithDefaultSerializer` has the same shape at `pydantic-core/src/serializers/type_serializers/with_default.rs:53`. The PR description's soundness argument covers address reuse, not GC accounting.

> 🔧 **Fix:** every Python object a validator or serializer tree holds is visited once per strong reference it actually holds. Test it: a schema with two `str` fields sharing one `default_factory` function must survive `gc.collect()` on a debug interpreter, and both its validator and serializer must still be collectable when dropped.

---

### 🟡 2 · What makes two `default` nodes equivalent is written by hand beside the struct, twice

`pydantic-core/src/validators/with_default.rs:144` · The next person to add a schema-derived field to `WithDefaultValidator` will compile cleanly and silently merge nodes that now behave differently. Nothing ties the key to the struct's fields.

The key is packed by hand in the validator's build:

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

The serializer repeats the same `DefaultType` projection at `pydantic-core/src/serializers/type_serializers/with_default.rs:37`:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
```

The struct itself is built with named fields: `default`, `on_error`, `validator`, `validate_default`, `copy_default`, `name`, `undefined`. A new field never forces an update to `flags`. The bit layout also assumes `OnError` keeps three variants or fewer.

> 🔧 **Fix:** the definition of "these two nodes are equivalent" has one home, owned with the struct and `DefaultType`, so adding a field without deciding its place in the key fails to compile or fails a test. Today's sharing ratio must stay the same.

---

### 🟡 3 · None of the key's "don't share" components has a test

`pydantic-core/src/validators/with_default.rs` and `pydantic-core/src/serializers/type_serializers/with_default.rs` change, and no test builds two `default` nodes over the same singleton inner node, in one schema, that differ in only one key component. Existing multi-field tests use function inners, which never share, or one schema per field. The only guard against dropping a key component is the default-object check in pydantic's `tests/test_edge_cases.py`.

| Case | Input (one schema, same inner, same default object unless stated) | Expected |
|---|---|---|
| `validate_default` differs | `x`: `int` default `'1'` with `validate_default=True`; `y`: same `'1'` without it | `{}` → `{'x': 1, 'y': '1'}` |
| `on_error` differs | `x`: `str` default with `on_error='omit'`; `y`: plain | `{'x': 1, 'y': 1}` → one `string_type` error, at `y` only |
| default vs factory | `x`: `any` with `default=list`; `y`: `any` with `default_factory=list` | `{}` → `x is list`, `y == []` |
| `takes_data` differs | same factory, `default_factory_takes_data` False vs True | each field is called with its own arity |
| inner differs, same `None` default | `nullable(int)` vs `nullable(str)`, both `default=None` | each field validates by its own type |
| serializer side | the factory / `takes_data` pairs above, through `to_python(exclude_defaults=True)` | each field is excluded only against its own default |

> 🔧 **Fix:** each row has a test that goes red if its component is dropped from the key, and the existing `with_default` tests keep passing.
