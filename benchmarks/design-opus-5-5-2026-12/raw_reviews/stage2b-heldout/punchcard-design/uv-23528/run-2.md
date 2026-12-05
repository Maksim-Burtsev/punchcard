## 🟠 Reshape #1 before merge.

One change is needed before merge. The resolver should keep asking `ArchiveHashPolicy` whether a registry file matches. It should not carry its own copy of the matching rule or a new public method that returns the raw hash list.

The shape is sound in most respects. Each step is its own commit, the commits change no behavior, and `lookup_for_verification` gives the policy builders one lookup path. The one problem is the matching rule: deciding "any listed hash is enough" for registry files now lives in two places. The installer uses one, the resolver's ranking uses the other, and nothing keeps them the same.

---

### 🟠 1 · Hash matching rule copied into the resolver instead of using `ArchiveHashPolicy::matches`

`crates/uv-resolver/src/prioritized_distribution.rs:424` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Steve McConnell (*Code Complete*).

The resolver ranks files with one copy of the matching rule, and the installer accepts them with another. If one changes, the resolver can mark a file `Matched` that the installer then rejects, or the reverse, with no compile error. This is a security-relevant path.

Before this change, `HashStrategy` alone decided which rule applies. `hash_validation` at `crates/uv-types/src/hash.rs:574` chooses `Any` for registry versions and `All` for URLs and paths, and all four ranking call sites asked the policy through `hash_policy.matches(hashes)`. The new helper in `crates/uv-resolver/src/prioritized_distribution.rs:420` writes the `Any` rule out again:

```rust
pub(crate) fn compare(expected: Option<&[HashDigest]>, advertised: &[HashDigest]) -> Self {
    match expected {
        None => Self::Matched,
        Some(_) if advertised.is_empty() => Self::Missing,
        Some(expected) if advertised.iter().any(|hash| expected.contains(hash)) => { // ← second copy of the `Any` rule
            Self::Matched
        }
        Some(_) => Self::Mismatched,
    }
}
```

The original rule is still at `crates/uv-distribution-types/src/hash.rs:74`, and the installer side still uses it. `crates/uv-distribution/src/index/registry_wheel_index.rs:300` calls `wheel.satisfies(hasher.archive_policy_for_package(...))`, and `crates/uv-lock/src/lock/mod.rs:6153` calls `ArchiveHashPolicy::from(validation).matches(...)`:

```rust
Self::Any(required) => {
    !required.is_empty() && hashes.iter().any(|hash| required.contains(hash))
}
```

The copy is only possible because of a new public method, `HashStrategy::hashes_for_package` (`crates/uv-types/src/hash.rs:240`). It returns the bare digest list and drops the `Any`/`All` choice. Its doc comment says it exists to avoid "constructing archive checks", but that check is a small enum holding a slice reference, so the method saves nothing. Callers are also left to interpret the result themselves: `version_map.rs:865` and `:927` add `.filter(|hashes| !hashes.is_empty())`, while the two `flat_index.rs` callers do not.

> 🧭 **Alternative:** Make the helper take the policy: `HashComparison::compare(policy: ArchiveHashPolicy<'_>, advertised: &[HashDigest])`. It should return `Matched` when `!policy.requires_validation()`, `Missing` when `advertised` is empty, and otherwise `policy.matches(advertised)` mapped to `Matched` or `Mismatched`. Keep the call sites on `hasher.archive_policy_for_package(...)` and delete the public `hashes_for_package`. `lookup_for_verification` can stay as the private shared lookup behind `validation_for_id`. The `version_map.rs` files already treated an empty policy differently from the `flat_index.rs` files before this change. Keep that difference, but write it once in a named form (for example a check on `policy.digests().is_empty()`) rather than as a `.filter` repeated at each call site. Either way, resolver ranking and installer acceptance then use the single `ArchiveHashPolicy::matches`.