## 🟠 Reshape #1 before merge.

Fix #1 before merge: send the comparison back through `ArchiveHashPolicy` so one function decides whether a hash matches. #2 is a note and doesn't block the merge.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | `HashComparison::compare` adds a second copy of the registry hash-match rule | `crates/uv-resolver/src/prioritized_distribution.rs:424` |
| 2 | 🟡 DESIGN NOTE | `hashes_for_package` makes callers interpret an `Option`/empty-slice sentinel | `crates/uv-types/src/hash.rs:240` |

---

### 🟠 1 · `HashComparison::compare` adds a second copy of the registry hash-match rule

`crates/uv-resolver/src/prioritized_distribution.rs:424` · Ranking now uses its own "any declared digest matches" check, while the installed-wheel index still uses `ArchiveHashPolicy::matches`. If the policy rule changes, ranking won't change with it and nothing will flag the difference.

*Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Steve McConnell (*Code Complete*).

<details>
<summary>Evidence</summary>

Before this change, all four ranking sites called `hash_policy.matches(hashes)`. Now `crates/uv-resolver/src/prioritized_distribution.rs:420` writes the match rule out again:

```rust
pub(crate) fn compare(expected: Option<&[HashDigest]>, advertised: &[HashDigest]) -> Self {
    match expected {
        None => Self::Matched,
        Some(_) if advertised.is_empty() => Self::Missing,
        Some(expected) if advertised.iter().any(|hash| expected.contains(hash)) => { // ← copy of Any rule
            Self::Matched
        }
        Some(_) => Self::Mismatched,
```

The original rule is still at `crates/uv-distribution-types/src/hash.rs:74`, and `hash_validation` picks between Any and All by `VersionId` kind at `crates/uv-types/src/hash.rs:576`:

```rust
Self::Any(required) => {
    !required.is_empty() && hashes.iter().any(|hash| required.contains(hash))
}
```

The installed-wheel index still goes through the policy, for example at `crates/uv-distribution/src/index/registry_wheel_index.rs:300`: `wheel.satisfies(hasher.archive_policy_for_package(...))`. Hash checking is a security path. The ranking code now hardcodes the Any-vs-All decision that `HashStrategy` makes everywhere else.

</details>

> 🧭 **Alternative:** Make `HashComparison::compare` take an `ArchiveHashPolicy<'_>` and return `Matched` / `Missing` / `Mismatched` from `requires_validation()` and `matches()`. Keep calling `archive_policy_for_package` at the four sites and delete `hashes_for_package`. The duplication fix stays, and the policy remains the only place that decides a match.

---

### 🟡 2 · `hashes_for_package` makes callers interpret an `Option`/empty-slice sentinel

`crates/uv-types/src/hash.rs:240` · The new public method returns three states — `None` (no check), `Some(&[])` ("required but undeclared"), and `Some(digests)` — and callers have to know what each one means. `version_map.rs` strips the empty case at both of its call sites and `flat_index.rs` keeps it, so the meaning of "required with no hash" is now decided separately by each caller.

*Principle:* **Keep the complexity on the implementer's side of the interface** — John Ousterhout (*A Philosophy of Software Design*), David Farley (*Modern Software Engineering*).

<details>
<summary>Evidence</summary>

`crates/uv-types/src/hash.rs:203` places the sentinel inside `lookup_for_verification`:

```rust
let missing: Option<&[HashDigest]> = match self.verification {
    HashVerification::Unspecified => return None,
    HashVerification::IfPresent(_) => None,
    // An empty list rejects every archive when a hash is required.
    HashVerification::Required(_) => Some(&[]),   // ← sentinel crosses into uv-resolver
};
```

`crates/uv-resolver/src/version_map.rs:862` and `:924` both strip it again with `.filter(|hashes| !hashes.is_empty())`. `crates/uv-resolver/src/flat_index.rs:214` and `:250` pass it through unchanged. The split existed before this change (`digests().is_empty()` vs. `requires_validation()`). The difference is that it now depends on how each caller reads a sentinel passed across a crate boundary, instead of on a named policy method.

</details>

> 🧭 **Alternative:** If card #1's policy-based `compare` lands, this method goes away. Otherwise, give the empty-required case a name on `HashStrategy` (or a small enum) so callers don't each re-interpret `Some(&[])`.