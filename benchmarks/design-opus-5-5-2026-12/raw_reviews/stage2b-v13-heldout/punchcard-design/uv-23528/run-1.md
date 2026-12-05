## 🟠 Reshape #1 before merge.

Before merge, have `HashComparison` go through `ArchiveHashPolicy::matches` instead of keeping its own copy of the matching rule. Then make `hashes_for_package` stop returning a placeholder value that callers have to decode.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Resolver keeps its own copy of the registry hash-match rule | `crates/uv-resolver/src/prioritized_distribution.rs:424` |
| 2 | 🟡 DESIGN NOTE | Public `hashes_for_package` returns a "required but undeclared" placeholder that callers must remove | `crates/uv-types/src/hash.rs:240` |

---

### 🟠 1 · Resolver keeps its own copy of the registry hash-match rule

`crates/uv-resolver/src/prioritized_distribution.rs:424` · The rule "a registry file needs only one matching digest" is now written in two places: in `uv-resolver`, and in `uv-types`/`uv-distribution-types`, where the cache and install paths use it. If one copy changes, the resolver will rank files differently from how install-time checks accept them, and nothing will report the mismatch.

*Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

<details>
<summary>Evidence</summary>

`crates/uv-resolver/src/prioritized_distribution.rs:420`: the new helper hardcodes "match any one digest" against raw digests:

```rust
pub(crate) fn compare(expected: Option<&[HashDigest]>, advertised: &[HashDigest]) -> Self {
    match expected {
        None => Self::Matched,
        Some(_) if advertised.is_empty() => Self::Missing,
        Some(expected) if advertised.iter().any(|hash| expected.contains(hash)) => { // ← "Any" rule, copy #2
```

The authoritative rule lives in `crates/uv-types/src/hash.rs:574`. That function decides any-versus-all per identity, and `ArchiveHashPolicy::matches` in `crates/uv-distribution-types/src/hash.rs` carries it out:

```rust
fn hash_validation<'a>(id: &VersionId, digests: &'a [HashDigest]) -> HashValidation<'a> {
    match id {
        VersionId::NameVersion { .. } => HashValidation::Any(digests),   // ← copy #1
        VersionId::ArchiveUrl { .. } | ... => HashValidation::All(digests),
```

Before this change, all four resolver call sites used `hash_policy.matches(hashes)`. `crates/uv-distribution/src/index/registry_wheel_index.rs:127` still does, through `archive_policy_for_package`. The new `hashes_for_package` accessor goes around `ArchiveHashPolicy`, so the resolver no longer follows the policy type it used to share with the cache and install paths.

</details>

> 🧭 **Alternative:** Have `HashComparison::compare` take the `ArchiveHashPolicy` returned by `archive_policy_for_package`, and decide `Missing` / `Matched` / `Mismatched` with `requires_validation()` and `matches()`. You still keep the four identical call sites folded into one helper. Then drop the raw-digest `hashes_for_package`.

---

### 🟡 2 · Public `hashes_for_package` returns a "required but undeclared" placeholder that callers must remove

`crates/uv-types/src/hash.rs:240` · The doc comment says this method returns "Declared hashes". In `Required` mode, though, it returns `Some(&[])` for a package with no declared hashes. Each caller therefore has to decide what an empty slice means. `version_map.rs` removes it at two places in the same way, and `flat_index.rs` leaves it in.

*Principle:* **Keep the complexity on the implementer's side of the interface** — John Ousterhout (*A Philosophy of Software Design*), Kent Beck (*Implementation Patterns*).

<details>
<summary>Evidence</summary>

`crates/uv-types/src/hash.rs:203`: the placeholder is created inside the private lookup:

```rust
HashVerification::Required(_) => Some(&[]),   // ← "An empty list rejects every archive"
```

`crates/uv-resolver/src/version_map.rs:865` and `:927` each undo it at the call site:

```rust
self.hasher.hashes_for_package(name, version)
    .filter(|hashes| !hashes.is_empty()),   // ← caller decodes the placeholder
```

The `flat_index.rs:215` and `:251` call sites pass it through unchanged. The two resolver paths already treated this case differently before the change (`digests().is_empty()` versus `requires_validation()`). The change makes the difference worse: it moves out of named policy checks and into whether each call site remembers to add a `.filter`.

</details>

> 🧭 **Alternative:** If Card 1 is adopted, this accessor goes away. Otherwise, keep the placeholder private (`lookup_for_verification` already is) and give the method a return type that separates "not verified" from "required, none declared". If the `version_map` / `flat_index` difference is intended, write it down in one place.