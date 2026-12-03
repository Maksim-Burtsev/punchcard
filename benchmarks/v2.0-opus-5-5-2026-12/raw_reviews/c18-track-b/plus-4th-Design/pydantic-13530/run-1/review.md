## 🟡 Ship with care.

Nothing here blocks the merge. The risk is in #1: every builder writes its own sharing key by hand, so the next field anyone adds to these nodes can make two different nodes share one cached copy without any error. Close #1 and #2 in this PR if you can.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The sharing key is a hand-packed copy of each node's fields, so the next field added silently aliases distinct nodes | `pydantic-core/src/validators/with_default.rs:144` |
| 2 | 🟡 DESIGN | No test pins that nodes differing only in flags stay distinct | `pydantic-core/src/validators/with_default.rs` |

---

### 🟡 1 · The sharing key is a hand-packed copy of each node's fields, so the next field added silently aliases distinct nodes

`pydantic-core/src/validators/with_default.rs:144` · Two fields that differ only in a newly added setting would get the same cached node, so the second field would validate using the first field's behaviour, and nothing would fail.

The cache is only correct if the key names everything that makes the node behave the way it does. That rule exists only as a comment. The validator builds its key from a second list of its own fields, packed into bits by hand:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
        let flags =
            default_kind | (on_error as u32) << 3 | u32::from(validate_default) << 5 | u32::from(copy_default) << 6; // ← must track every field of WithDefaultValidator
```

The serializer at `pydantic-core/src/serializers/type_serializers/with_default.rs:37` repeats the same `DefaultType` → (object, kind) encoding word for word:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
```

Here is how it breaks:
- **A new field:** if someone adds a field to `WithDefaultValidator` (read from the schema or the config) and doesn't add it to `flags`, nodes that should differ get merged.
- **A new `DefaultType` variant:** it has to be added in both places.
- **A fourth `OnError` variant:** `on_error` gets two bits at shift 3. A fourth variant (value 3) would still fit, but a fifth would spill into the `validate_default` bit and collide with it.

None of these compile errors would catch this, and the shared node only shows up at runtime, on the second field.

> 🔧 **Fix:** Keep what identifies a node next to the data that defines it. The node type should produce its own key from the same values it is built from, and the key for `DefaultType` should live in one place. Then a new field or variant can't skip the key without someone noticing. `Optional[str] = None` fields must still share one node.

---

### 🟡 2 · No test pins that nodes differing only in flags stay distinct

`pydantic-core/src/validators/with_default.rs`, `pydantic-core/src/validators/nullable.rs` and the two serializer counterparts all change, and the diff adds no test. These are the over-sharing cases that matter:

| Case | Input | Expected |
|---|---|---|
| Same inner validator and default, different `validate_default` | Model with `a: str = 1` and `b: str = Field(1, validate_default=True)` | `a` keeps `1` unchanged; `b` raises a validation error |
| Same inner validator and default, different `on_error` | Two `default` fields over `int` with default `None`, one `on_error='omit'`, one `'raise'` | Invalid input is omitted for the first and raises for the second |
| Same default factory, different `takes_data` | Two fields sharing one factory, one declared to take data and one not | Each factory is called with its own signature |
| Same inner serializer, different default | `x: Optional[str] = None` and `y: Optional[str] = 'a'`, dumped with `exclude_defaults=True` | Each field is excluded only when its value equals its own default |

> 🔧 **Fix:** Add a test for each row, in a single model or schema build so the cache is actually hit. Each one should fail if a flag is dropped from the key.

---

Neither finding blocks the merge. I traced the code by reading it and ran no tests or builds. The address-as-key reasoning holds: the cached node holds strong references to its inner node and its default object, so neither address can be reused while it is a key. The cache only lives inside the per-build `DefinitionsBuilder`, which is created at `validators/mod.rs:146` and `serializers/mod.rs:70`, so it never outlives one schema build.
