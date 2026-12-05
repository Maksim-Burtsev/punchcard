## 🟠 Reshape #1 before merge, notes #2.

Before merge, have the comparison go through `ArchiveHashPolicy::matches` again instead of a new copy of the matching rule in the resolver.

The refactor removes four copies of the hash-ranking block, which is worth keeping. But to do it, it pulls raw digests out of `HashStrategy` and re-implements the "any digest matches" rule in `uv-resolver`. Resolver ranking and install-time verification now each have their own copy of that rule.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | `HashComparison::compare` makes a second copy of the registry hash-matching rule | `crates/uv-resolver/src/prioritized_distribution.rs:424` |
| 2 | 🟡 DESIGN NOTE | Public `hashes_for_package` makes callers decode an empty-list sentinel | `crates/uv-types/src/hash.rs:240` |

---

### 🟠 1 · `HashComparison::compare` makes a second copy of the registry hash-matching rule

`crates/uv-resolver/src/prioritized_distribution.rs:424` · If the registry matching rule in `uv-distribution-types` changes, the resolver's ranking will silently disagree with the archive checks in `registry_wheel_index`.

*Principle:* **Treat duplicated knowledge as a defect** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

<details>
<summary>Evidence</summary>

The new helper at `crates/uv-resolver/src/prioritized_distribution.rs:420` hard-codes "any match" semantics:

```rust
pub(crate) fn compare(expected: Option<&[HashDigest]>, advertised: &[HashDigest]) -> Self {
    match expected {
        None => Self::Matched,
        Some(_) if advertised.is_empty() => Self::Missing,
        Some(expected) if advertised.iter().any(|hash| expected.contains(hash)) => { // ← copied rule
```

The rule already has one home, `crates/uv-distribution-types/src/hash.rs:68`. The choice between Any and All is made from the `VersionId` kind by `hash_validation` at `crates/uv-types/src/hash.rs:574`. `hashes_for_package` throws that `VersionId` away (`.map(|(_, hashes)| hashes)`):

```rust
Self::Any(required) => {
    !required.is_empty() && hashes.iter().any(|hash| required.contains(hash))  // ← authoritative copy
}
```

Before this change, all four call sites called `hash_policy.matches(hashes)`. Install-time code still uses the policy path (`crates/uv-distribution/src/index/registry_wheel_index.rs:127`, `archive_policy_for_package` → `satisfies`). That leaves two encodings of the same rule, one for ranking and one for verifying.

</details>

> 🧭 **Alternative:** Have `HashComparison::compare` take an `ArchiveHashPolicy<'_>` and decide using `requires_validation()` and `matches()`, so the four call sites stay deduplicated and the rule keeps one home. Then delete `hashes_for_package`.

---

### 🟡 2 · Public `hashes_for_package` makes callers decode an empty-list sentinel

`crates/uv-types/src/hash.rs:240` · The new cross-crate API returns `Some(&[])` to mean "hashes required but none declared", and each resolver call site now decides for itself what that means.

*Principle:* **Weaken the kind of agreement as distance grows** — Robert C. Martin (*Clean Architecture*), Mark Richards & Neal Ford (*Fundamentals of Software Architecture*).

<details>
<summary>Evidence</summary>

The sentinel is defined privately at `crates/uv-types/src/hash.rs:207`, and the public method passes it straight through:

```rust
// An empty list rejects every archive when a hash is required.
HashVerification::Required(_) => Some(&[]),
```

The two callers in `crates/uv-resolver/src/version_map.rs` (lines 865 and 927) turn the sentinel into "no policy":

```rust
.hashes_for_package(&filename.name, &filename.version)
.filter(|hashes| !hashes.is_empty()),   // ← caller re-interprets sentinel
```

The callers in `crates/uv-resolver/src/flat_index.rs` (lines 215 and 251) pass it through unchanged. These two files already treated an empty required set differently before this change. The diff keeps that difference, but moves it out of the policy type and into a `.filter` that the reader has to notice and understand.

</details>

> 🧭 **Alternative:** Pass `ArchiveHashPolicy` across the crate boundary (as in #1), so the meaning of "required but empty" stays inside `uv-types`/`uv-distribution-types`. If `version_map` really needs different behavior, give it a named method on the policy rather than a call-site `.filter`.