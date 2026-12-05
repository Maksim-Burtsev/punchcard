## 🟠 Reshape #1 before merge.

Sharing `nullable` nodes in a per-build cache on `DefinitionsBuilder` fits this codebase. The `default` key is the problem: it hand-copies the validator's fields into a bit-packed `u32` that nothing ties back to the struct, so derive it from the struct before merging. The two notes don't block.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Share-key is a hand-packed second copy of `WithDefaultValidator`'s fields | `pydantic-core/src/validators/with_default.rs:149` |
| 2 | 🟡 DESIGN NOTE | `default`-node sharing is justified only by a synthetic workload; the real codebase measured shows no gain | `pydantic-core/src/validators/with_default.rs:151` |
| 3 | 🟡 DESIGN NOTE | `DefaultType` key encoding is copied in the validator and the serializer | `pydantic-core/src/serializers/type_serializers/with_default.rs:37` |

---

### 🟠 1 · Share-key is a hand-packed second copy of `WithDefaultValidator`'s fields

`pydantic-core/src/validators/with_default.rs:149` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

The cache is only correct if the key lists every field that changes behaviour, but that list lives in a shift expression separate from the struct definition. Suppose someone later adds a schema-driven field to `WithDefaultValidator`, or a new `OnError` variant that needs more than two bits. Nothing will fail to compile. Two nodes that now behave differently will share one key, and every schema built afterwards gets whichever node was built first.

The struct, at `pydantic-core/src/validators/with_default.rs:91`:

```rust
pub struct WithDefaultValidator {
    default: DefaultType,
    on_error: OnError,
    validator: Arc<CombinedValidator>,
    validate_default: bool,
    copy_default: bool,
    name: String,              // ← derived from validator
    undefined: Py<PyAny>,      // ← constant
}
```

The separately maintained copy of the identity fields, at `pydantic-core/src/validators/with_default.rs:149`:

```rust
let flags =
    default_kind | (on_error as u32) << 3 | u32::from(validate_default) << 5 | u32::from(copy_default) << 6;
//               ← bit positions chosen by hand; a new field or a wider OnError has no compile-time check
let key = SharedNodeKey::new(Self::EXPECTED_TYPE, &validator, default_object, flags);
```

> 🧭 **Alternative:** Put a `fn share_key(&self) -> SharedNodeKey` on `WithDefaultValidator` (and on `WithDefaultSerializer`), next to the fields. Make it destructure the struct exhaustively, with no `..`: `let Self { default, on_error, validator, validate_default, copy_default, name: _, undefined: _ } = self;`. Adding a field then becomes a compile error at the key, so the author has to decide whether it is part of the node's identity. Build the node, then intern it through that method. The duplicate is dropped straight away, so the retained-memory saving stays the same, and the bit-packing goes away in favour of plain derived `Hash`/`Eq` key fields.

---

### 🟡 2 · `default`-node sharing is justified only by a synthetic workload; the real codebase measured shows no gain

`pydantic-core/src/validators/with_default.rs:151` · *Principle:* **Refuse structural degradation bought with unmeasured performance** — Martin Fowler (*Refactoring*), David Farley (*Modern Software Engineering*).

`shared_nodes` lives on the builder, and `SchemaValidator::py_new` creates a new builder for each build (`pydantic-core/src/validators/mod.rs:146`). So nodes are only shared inside one model's schema. The −21% figure comes from 2000 models that each repeat the same `Optional[str] = None` field 20 times, which is the best case for this design. The one real codebase in the description, `google-genai`, shows "no measurable change". The two node kinds also carry different risk. The `nullable` key is just the inner `Arc`, with nothing hand-projected. The `default` key brings in the fragile projection from card 1 and the second copy in card 3.

> 🧭 **Alternative:** Keep `nullable` sharing, which needs no projected fields, and land `default` sharing once it shows a gain on a real model-heavy codebase, measured with only `nullable` sharing in place as the baseline. If it ships now, ship it with the card 1 reshape.

---

### 🟡 3 · `DefaultType` key encoding is copied in the validator and the serializer

`pydantic-core/src/serializers/type_serializers/with_default.rs:37` · *Principle:* **Treat duplicated knowledge as a defect on sight** — Steve McConnell (*Code Complete*), Kent Beck (*Implementation Patterns*).

Both builders turn `DefaultType` into `(object, kind)` with the same bit layout. If a `DefaultType` variant is added or the encoding changes, both copies have to be updated together.

The serializer's copy, at `pydantic-core/src/serializers/type_serializers/with_default.rs:37`:

```rust
let (default_object, default_kind) = match &default {
    DefaultType::None => (None, 0),
    DefaultType::Default(obj) => (Some(obj), 1),
    DefaultType::DefaultFactory(obj, takes_data) => (Some(obj), 2 | u32::from(*takes_data) << 2), // ← same layout as validator
};
```

The same `match` appears at `pydantic-core/src/validators/with_default.rs:144`. `DefaultType` is defined in that file at line 28 and re-exported to the serializer through `pydantic-core/src/validators/mod.rs:74`.

> 🧭 **Alternative:** Add one `DefaultType::share_key(&self) -> (Option<&Py<PyAny>>, u32)` next to the enum in `validators/with_default.rs` and call it from both builders. That leaves one place that defines how a default is identified.