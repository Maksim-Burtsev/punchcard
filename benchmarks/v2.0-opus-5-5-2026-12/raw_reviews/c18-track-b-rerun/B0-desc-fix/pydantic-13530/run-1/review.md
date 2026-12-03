## 🟠 Ship after #1.

Finding #1 must be fixed before merge: when shared `default` nodes hold a Python object, Python's cyclic garbage collector can wipe that object while live code still uses it. #2 and #3 can be done in this PR or soon after.

I built base and head pydantic-core offline in throwaway worktrees and ran the probes below against both. Nothing was posted and the full suite was not run.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Shared nodes report their Python objects to the GC once per parent, so the GC clears live objects | `pydantic-core/src/validators/with_default.rs:151` |
| 2 | 🟡 DESIGN | The "fully described by" key is a hand-packed copy of the node's fields, kept in sync by nobody | `pydantic-core/src/validators/with_default.rs:144` |
| 3 | 🟡 DESIGN | Node sharing ships with no test | `pydantic-core/src/validators/with_default.rs` |

---

### 🔴 1 · Shared nodes report their Python objects to the GC once per parent, so the GC clears live objects

`pydantic-core/src/validators/with_default.rs:151` · Any model where two fields use the same default or `default_factory` object over a shared leaf like `str` or `int` can have that object cleared by `gc.collect()` while it is still referenced elsewhere.

The PR description's safety argument covers address reuse. It does not cover GC traversal. The diff returns one cached node to every parent that asks for the same key:

```rust
        let key = SharedNodeKey::new(Self::EXPECTED_TYPE, &validator, default_object, flags);
        if let Some(shared) = definitions.get_shared_node(&key) {
            return Ok(shared.clone());
        }
```

Traversal of an `Arc` goes straight through to its contents (`pydantic-core/src/py_gc.rs:53`), so each parent visits the shared node again:

```rust
impl<T: PyGcTraverse> PyGcTraverse for Arc<T> {
    fn py_gc_traverse(&self, visit: &PyVisit<'_>) -> Result<(), PyTraverseError> {
        T::py_gc_traverse(self, visit)
    }
}
```

The node then reports its default through `impl_py_gc_traverse!(WithDefaultValidator { default, validator })` once per parent, even though it holds only one reference. The codebase already avoids this for the nodes it shares today: `impl_py_gc_traverse!(DefinitionRefValidator {});` at `pydantic-core/src/validators/definitions.rs:72` reports nothing, and only the definitions map, which owns each node once, traverses it.

I ran a three-field `typed_dict` with the same `default_factory` on each field. The probe compares the refcount change from building `SchemaValidator` with the hits in `gc.get_referents(v)`:

```pycon
# main
references the validator holds: 3, times tp_traverse visits it: 3
# this PR
references the validator holds: 1, times tp_traverse visits it: 3
```

When those counts differ, the cyclic GC counts too few outside references. In the second probe, a running function keeps a callable `Factory()` instance in a local as `keep`. Two fields use it as `default_factory`. The validator is then made cyclic garbage, and `gc.collect()` runs before the function calls `vars(keep)` and `keep()`:

```pycon
# main
{'value': 'ok'}
ok
# this PR
{}
AttributeError: 'Factory' object has no attribute 'value'
```

`SchemaSerializer` shows the same mismatch through `WithDefaultSerializer` (held 1, visited 3). A common case is `created: datetime = Field(default_factory=now)` next to `updated: datetime = Field(default_factory=now)` on an `int` or `str` field.

> 🔧 **Fix:** each Python reference held under the validator and serializer trees is reported to `tp_traverse` exactly once, however many parents share the node; a test pins "references held == visits" and the live-factory-survives-`gc.collect()` case, and both default and default-factory fields still validate and serialize as before.

---

### 🟡 2 · The "fully described by" key is a hand-packed copy of the node's fields, kept in sync by nobody

`pydantic-core/src/validators/with_default.rs:144` · If someone later adds a field or a `DefaultType` variant and forgets to update this bit-packing, the code will quietly reuse a node that behaves differently. Nothing fails at compile time or in a test.

The validator encodes the default and its flags by hand:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
        let flags =
            default_kind | (on_error as u32) << 3 | u32::from(validate_default) << 5 | u32::from(copy_default) << 6;
```

The serializer repeats the same mapping at `pydantic-core/src/serializers/type_serializers/with_default.rs:37`:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
```

The claim that the key covers the node is correct today, but only the comment says so. The key is a third description of `WithDefaultValidator`, alongside its struct and its builder.

> 🔧 **Fix:** the sharing key is derived from the same definition as the node's fields and `DefaultType`, kept in one place, so a new field or variant cannot be left out of it; current sharing for `Optional[x] = None` stays as it is.

---

### 🟡 3 · Node sharing ships with no test

`pydantic-core/src/validators/with_default.rs`, `validators/nullable.rs` and their serializer counterparts change, and no test in the diff covers these cases:

| Case | Input | Expected |
|---|---|---|
| Flags that differ prevent sharing | two `with_default_schema(str_schema(), default=X)` fields, one with `validate_default=True` and one without | each field keeps its own behavior: only the first validates `X` |
| `on_error` differs | same default and inner schema, `on_error='default'` vs `'raise'` | invalid input to the first returns the default; the second raises |
| `default_factory_takes_data` differs | same factory object, `takes_data` True on one field only | the factory receives data only on that field |
| Shared `nullable` / `default` across fields | many `Optional[str] = None` fields in one model | `None`, missing and string inputs validate and serialize the same as on main |

> 🔧 **Fix:** each row has a test that fails with the sharing commits reverted, or with the matching flag left out of the key.
