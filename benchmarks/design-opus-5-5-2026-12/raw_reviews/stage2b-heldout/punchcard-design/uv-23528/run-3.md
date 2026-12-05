## 🟡 Right shape, notes #1…#2.

Fine to merge. Two pieces of design debt are worth fixing in this PR or a follow-up: the resolver now has its own copy of the "any digest matches" rule, and the new `HashStrategy::hashes_for_package` API returns an empty-slice sentinel that callers read in two different ways.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN NOTE | Registry hash matching now lives in two places | `crates/uv-resolver/src/prioritized_distribution.rs:424` |
| 2 | 🟡 DESIGN NOTE | `hashes_for_package` exposes an empty-slice sentinel that callers read two ways | `crates/uv-types/src/hash.rs:207` |

---

### 🟡 1 · Registry hash matching now lives in two places

`crates/uv-resolver/src/prioritized_distribution.rs:424` · *Principle:* **Treat duplicated knowledge as a defect on sight.** Sources: John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

Before this change, resolver ranking and archive verification used one rule: `ArchiveHashPolicy::matches`. Now the resolver has its own copy of that rule. If one copy changes and the other doesn't, the resolver can rank a file as `Matched` while archive verification rejects it, or the other way round.

The duplication has two parts. `HashComparison::compare` in `crates/uv-resolver/src/prioritized_distribution.rs:420-428` repeats the "any declared digest matches" check:

```rust
Some(expected) if advertised.iter().any(|hash| expected.contains(hash)) => {  // ← copy of the Any rule
    Self::Matched
}
```

It also hard-codes a decision that `uv-types` owns: that registry identities use "any" rather than "all" matching. That decision lives in `crates/uv-types/src/hash.rs:576`:

```rust
VersionId::NameVersion { .. } => HashValidation::Any(digests),  // ← the registry Any/All decision
```

The rule it copies is in `crates/uv-distribution-types/src/hash.rs:74-76`:

```rust
Self::Any(required) => {
    !required.is_empty() && hashes.iter().any(|hash| required.contains(hash))
}
```

The commit avoids building an `ArchiveHashPolicy` for this check. That enum is a borrowed `Copy` value, and the PR gives no measurement showing that avoiding it matters.

> 🧭 **Alternative:** Keep the new `compare` helper, but have it take the policy from `archive_policy_for_package` and call `ArchiveHashPolicy::matches`, so the rule and the Any/All choice each stay in one place. If you keep the slice-based signature, have it call `ArchiveHashPolicy::Any(expected).matches(advertised)` instead of repeating the check. Either way, all four call sites still get one shared `Missing` / `Matched` / `Mismatched` mapping.

---

### 🟡 2 · `hashes_for_package` exposes an empty-slice sentinel that callers read two ways

`crates/uv-types/src/hash.rs:207` · *Principle:* **Keep the complexity on the implementer's side of the interface.** Sources: John Ousterhout (*A Philosophy of Software Design*), David Farley (*Modern Software Engineering*).

The new public `HashStrategy::hashes_for_package` (`crates/uv-types/src/hash.rs:240`) returns `Some(&[])` to mean "hashes are required but none were declared". Every caller now has to know that convention and handle it at the call site.

The sentinel is set in `crates/uv-types/src/hash.rs:205-207`:

```rust
HashVerification::IfPresent(_) => None,
// An empty list rejects every archive when a hash is required.
HashVerification::Required(_) => Some(&[]),   // ← sentinel now crosses the public API
```

The four call sites the PR meant to unify still disagree. `crates/uv-resolver/src/version_map.rs:865` and `:927` remove the sentinel, so the result becomes `Matched`:

```rust
self.hasher
    .hashes_for_package(&filename.name, &filename.version)
    .filter(|hashes| !hashes.is_empty()),   // ← reinterprets "reject all" as "no policy"
```

`crates/uv-resolver/src/flat_index.rs:214-217` passes it through unchanged, so the result becomes `Missing` or `Mismatched`. This split existed before the PR, as `digests().is_empty()` versus `requires_validation()`. Since this refactor is the step that names the shared operation, it is the natural place to make the split explicit. As it stands, it is hidden in a `.filter` that the next reader can easily miss.

> 🧭 **Alternative:** Return a small enum from `hashes_for_package` instead of an `Option` slice, with one variant for "not verified", one for "declared digests", and one for "required but undeclared". Then `HashComparison::compare` handles all three cases in one place. If the different handling in `version_map.rs` is intended, make it an explicit argument or method name instead of a `.filter` at two call sites. This keeps the current behaviour, so it stays a refactor-only change.