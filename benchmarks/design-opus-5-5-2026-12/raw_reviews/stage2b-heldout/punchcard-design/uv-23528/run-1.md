## 🟠 Reshape #1 before merge.

Before merging, make `HashComparison::compare` take the `ArchiveHashPolicy` that `HashStrategy` already builds, and drop the new raw-slice `hashes_for_package` API. Today the rule for matching registry hashes would live in two places.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Resolver ranking re-implements the registry hash-matching rule outside `ArchiveHashPolicy` | `crates/uv-resolver/src/prioritized_distribution.rs:420` |
| 2 | 🟡 DESIGN NOTE | `hashes_for_package` leaks the "required but undeclared" `Some(&[])` marker to call sites | `crates/uv-types/src/hash.rs:240` |

---

### 🟠 1 · Resolver ranking re-implements the registry hash-matching rule outside `ArchiveHashPolicy`

`crates/uv-resolver/src/prioritized_distribution.rs:420` · *Principle:* **Treat duplicated knowledge as a defect on sight**: John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

Two code paths need the same rule for registry hashes. The resolver uses it to rank files, and the cache and installer side (`registry_wheel_index.rs`) uses it to accept files. Before this diff, both got the rule from `ArchiveHashPolicy::matches`. After it, the resolver has its own copy, which hardcodes "any digest matches". If the rule changes in `hash_validation` or `ArchiveHashPolicy`, ranking will quietly stop agreeing with verification on a hash-checking path.

The new comparison in `prioritized_distribution.rs:420` hardcodes the Any semantics:

```rust
pub(crate) fn compare(expected: Option<&[HashDigest]>, advertised: &[HashDigest]) -> Self {
    match expected {
        None => Self::Matched,
        Some(_) if advertised.is_empty() => Self::Missing,
        Some(expected) if advertised.iter().any(|hash| expected.contains(hash)) => {   // ← second copy of the Any rule
            Self::Matched
        }
        Some(_) => Self::Mismatched,
    }
}
```

The rule's existing home is `crates/uv-distribution-types/src/hash.rs:74`. `hash_validation` (`crates/uv-types/src/hash.rs:574`) chooses Any or All based on the kind of `VersionId`:

```rust
Self::Any(required) => {
    !required.is_empty() && hashes.iter().any(|hash| required.contains(hash))   // ← authoritative rule
}
```

The other consumer still goes through the policy. `crates/uv-distribution/src/index/registry_wheel_index.rs:300` calls `wheel.satisfies(hasher.archive_policy_for_package(...))`.

> 🧭 **Alternative:** Keep the useful part of this PR: one shared function replacing four copy-pasted blocks. Change its signature to `HashComparison::compare(policy: ArchiveHashPolicy<'_>, advertised: &[HashDigest])` and give it three branches: `!policy.requires_validation()` returns `Matched`, empty `advertised` returns `Missing`, otherwise `policy.matches(advertised)`. Have callers pass `hasher.archive_policy_for_package(..)`, and delete `hashes_for_package` (`crates/uv-types/src/hash.rs:240`). The goal of avoiding "constructing archive checks" doesn't justify a second door: `ArchiveHashPolicy` is a `Copy` enum over borrowed slices, and the PR includes no measurement. The `lookup_for_verification` extraction can stay as a private helper behind `validation_for_id`.

---

### 🟡 2 · `hashes_for_package` leaks the "required but undeclared" `Some(&[])` marker to call sites

`crates/uv-types/src/hash.rs:240` · *Principle:* **Keep the complexity on the implementer's side of the interface**: John Ousterhout (*A Philosophy of Software Design*), Kent Beck (*Implementation Patterns*).

In required mode, a package with no declared hashes is meant to reject every archive. Before, that meaning was hidden inside `ArchiveHashPolicy::Any(&[])`, whose `matches` returns false. The new public function hands callers a bare `Option<&[HashDigest]>`, so each call site must decode `Some(&[])` itself, and the current call sites already decode it in two different ways. Anyone adding a fifth call site has to know about this marker.

`crates/uv-types/src/hash.rs:206` creates the marker:

```rust
// An empty list rejects every archive when a hash is required.
HashVerification::Required(_) => Some(&[]),
```

`crates/uv-resolver/src/version_map.rs:862` turns it back into "no requirement", while `flat_index.rs:214` passes it through unchanged:

```rust
let hash = HashComparison::compare(
    self.hasher
        .hashes_for_package(&filename.name, &filename.version)
        .filter(|hashes| !hashes.is_empty()),   // ← caller-side interpretation of the marker
    hashes,
);
```

> 🧭 **Alternative:** Once #1 is applied, the marker stays inside `ArchiveHashPolicy`. The version-map/flat-index difference in how empty required sets are handled existed before this PR. If it is intended, make it one explicit, named choice inside `HashComparison::compare`, such as a documented parameter or a separate constructor, with a doc comment giving the reason. Don't leave it as a `.filter` repeated at two of the four call sites.