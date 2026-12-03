## 🟠 Ship after #1.

Finding #1 has to be fixed before merge. A shared `default` node misleads Python's cycle collector, and the collector then clears a `default_factory` that is still in use. #2 and #3 can be done in this PR or a later one.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | A shared `default` node reports its default to the GC once per field, so the collector clears a factory that is still in use | `pydantic-core/src/validators/with_default.rs:152` |
| 2 | 🟡 DESIGN | The sharing key repeats the node's field list by hand, so a new `default` option will quietly merge nodes that behave differently | `pydantic-core/src/validators/with_default.rs:144` |
| 3 | 🟡 DESIGN | Node sharing ships with no test | `pydantic-core/src/validators/with_default.rs` |

---

### 🔴 1 · A shared `default` node reports its default to the GC once per field, so the collector clears a factory that is still in use

`pydantic-core/src/validators/with_default.rs:152` · Any program where two fields share a default object or factory that the GC tracks can have that object cleared while it is still in use.

The diff returns the cached `Arc` to every field whose key matches:

```rust
        if let Some(shared) = definitions.get_shared_node(&key) {
            return Ok(shared.clone());   // ← two fields now own one node, which holds one ref to `default`
        }
```

But GC traversal follows every `Arc` edge with no deduplication, at `pydantic-core/src/py_gc.rs:53`:

```rust
impl<T: PyGcTraverse> PyGcTraverse for Arc<T> {
    fn py_gc_traverse(&self, visit: &PyVisit<'_>) -> Result<(), PyTraverseError> {
        T::py_gc_traverse(self, visit)   // ← reached once per parent field
    }
}
```

The node then reports its `default` on each of those visits, at `pydantic-core/src/validators/with_default.rs:173`:

```rust
impl_py_gc_traverse!(WithDefaultValidator { default, validator });
```

Before this change, each field's node held its own reference, so visits matched references. Now N fields report N references while holding one. CPython subtracts one per visit, so a collection can find the factory unreachable while a frame still holds it, and then calls `tp_clear` on it. I ran both trees with the same script: two `str` fields share `default_factory=make_id`, the validator sits in a garbage cycle, and the frame keeps `make_id`.

```pycon
# main
make_id.__defaults__ after gc.collect(): ('x',)
# this PR
make_id.__defaults__ after gc.collect(): None
```

`WithDefaultSerializer` makes the same over-report through `impl_py_gc_traverse!(WithDefaultSerializer { default, serializer })` at `serializers/type_serializers/with_default.rs:53` (I confirmed this by reading the code; I did not run it). On a debug CPython the same over-count fails the `refcount is too small` assertion.

> 🔧 **Fix:** the number of times traversal reports each Python object must equal the number of references held to it. That has to stay true for shared nodes in both the validator and serializer trees. Add a test that goes red on this PR: a shared `default_factory` survives `gc.collect()` with its validator in a cycle.

---

### 🟡 2 · The sharing key repeats the node's field list by hand, so a new `default` option will quietly merge nodes that behave differently

`pydantic-core/src/validators/with_default.rs:144` · The next person to add an option to the `default` schema must also add it to a hand-packed bit field. If they forget, every field with that option silently gets the first matching field's behavior.

The key is a separate copy of what `WithDefaultValidator` contains. It is packed into a `u32` with hand-picked shifts:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
        let flags =
            default_kind | (on_error as u32) << 3 | u32::from(validate_default) << 5 | u32::from(copy_default) << 6;
```

The serializer repeats the same `DefaultType`-to-key match at `pydantic-core/src/serializers/type_serializers/with_default.rs:37`:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
```

Neither the struct nor the compiler ties the key to the fields. Adding a field to `WithDefaultValidator` compiles cleanly whether or not the key includes it. The code gives no sign that two nodes have been merged wrongly; only the behavior changes.

> 🔧 **Fix:** derive the sharing key from one definition of what makes a node unique, so a field the key leaves out fails to compile or fails a test. Every key that exists today must still produce the same sharing.

---

### 🟡 3 · Node sharing ships with no test

`pydantic-core/src/validators/with_default.rs`, `validators/nullable.rs` and the two matching serializer files change, and no test in the diff covers these cases:

| Case | Input | Expected |
|---|---|---|
| identical wrappers are shared and stay correct | two `Optional[str] = None` fields in one schema | both validate and serialize on their own; `None` and missing input give the right result for each field |
| a differing flag stops sharing | two `default` fields over `str_schema()` with the same default, one with `on_error='omit'` and one with `validate_default=True` | each field keeps its own `on_error` / `validate_default` behavior |
| different default objects are not merged | `default=[]` on one field and a separate `[]` on another, both over `any_schema()` | each field returns a copy of its own default; changing one does not change the other |

> 🔧 **Fix:** each row needs a test that fails when sharing is broken in the way the row describes. Existing `with_default` and `nullable` tests should still pass.

---

Out of scope, but worth a look: `DefinitionRef::py_gc_traverse` (`pydantic-core/src/definitions.rs:112`) already traverses into a definition once for each reference to it, so any definition referenced more than once can over-report in the same way.

Probes: `/tmp/pc-probe-13530/` holds `gc_clears_live_factory.py` (the main vs PR demo in #1) and `gc_double_visit.py` (reference count vs visit count). Run each with a built pydantic-core's interpreter and `-I`. The base and head build trees have been removed.
