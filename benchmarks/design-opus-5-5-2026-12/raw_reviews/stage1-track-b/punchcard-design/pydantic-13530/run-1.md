## 🟠 Reshape #1…#2 before merge.

Keep the build-scoped sharing, but before merge, build each node's sharing key in the node's own module so that adding a field can't silently leave it out, then send the branch to `/punchcard`.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Sharing key is a hand-packed copy of `WithDefaultValidator`'s fields that will drift when the struct grows | `pydantic-core/src/validators/with_default.rs:149` |
| 2 | 🟡 DESIGN NOTE | `DefaultType` → key encoding is copied verbatim into the serializer | `pydantic-core/src/serializers/type_serializers/with_default.rs:37` |

---

### 🟠 1 · Sharing key is a hand-packed copy of `WithDefaultValidator`'s fields that will drift when the struct grows

`pydantic-core/src/validators/with_default.rs:149` · *Principle:* **Leave exactly one door to state an invariant depends on** — Martin Fowler (*Refactoring*), Kent Beck (*Implementation Patterns*).

Correctness now depends on the bit-packed `flags` listing every field that changes how a `default` node behaves. If someone later adds a field (a new schema key or config option) and doesn't also add a bit here, nothing fails to compile. Two nodes that behave differently would then share one instance, and every model built in the same schema build would get the wrong validation. The struct lives in one place, at `pydantic-core/src/validators/with_default.rs:91`:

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

The key that mirrors it is built separately, by hand, at `pydantic-core/src/validators/with_default.rs:149`:

```rust
        let flags =
            default_kind | (on_error as u32) << 3 | u32::from(validate_default) << 5 | u32::from(copy_default) << 6;  // ← must track every field above, by hand
        let key = SharedNodeKey::new(Self::EXPECTED_TYPE, &validator, default_object, flags);
```

This drift risk sits on the main schema-build path for every model. The only realistic workload the description measured (`google-genai`) shows "no measurable change"; the 21% saving comes from a synthetic 2000×20 `Optional[str] = None` app. So a recurring maintenance hazard is being taken on for a gain that, so far, shows up only in that one kind of codebase.

> 🧭 **Alternative:** Build the key from the same values that build the node, in a way the compiler checks. One option: put the build-relevant fields in a small `#[derive(PartialEq, Eq, Hash)]` params struct, store it inside `WithDefaultValidator`, and key on `(inner ptr, default ptr, params)`. Another: a `fn share_key(&self)` that destructures `let Self { default, on_error, validator, validate_default, copy_default, name: _, undefined: _ } = self;`, so a new field won't compile until someone decides whether it belongs in the key. Hand-shifted bit offsets (`<< 3`, `<< 5`, `<< 6`) go away in both cases. Sharing within a build and the "cache holds strong refs" rule for address keys stay as they are.

---

### 🟡 2 · `DefaultType` → key encoding is copied verbatim into the serializer

`pydantic-core/src/serializers/type_serializers/with_default.rs:37` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Steve McConnell (*Code Complete*).

How a `DefaultType` becomes an `(object, kind bits)` pair now exists in two files. If the enum gains a variant, or `takes_data` moves to another bit, one copy changes and the other keeps encoding the old layout without any error. The serializer copy is at `pydantic-core/src/serializers/type_serializers/with_default.rs:37`:

```rust
        let (default_object, default_kind) = match &default {
            DefaultType::None => (None, 0),
            DefaultType::Default(obj) => (Some(obj), 1),
            DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2),
        };
```

The validator has an identical copy at `pydantic-core/src/validators/with_default.rs:144`. It shifts `on_error` to bit 3, so it also relies on `takes_data` staying at bit 2. The cost is small today because both copies sit next to the enum's only definition. That's why this is a note rather than a blocker.

> 🧭 **Alternative:** Add one method next to the enum in `pydantic-core/src/validators/with_default.rs`, for example `impl DefaultType { pub(crate) fn share_identity(&self) -> (Option<&Py<PyAny>>, u32) }`. Call it from both builders. If you adopt card 1's params struct, return a small hashable value instead of raw bits.