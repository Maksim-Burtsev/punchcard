I found no regression in this change. The new helpers produce the same `HashComparison` result as the code they replace in every case I traced:

- **Strategies covered:** no verification, verify-if-present (including the fallback from a local version to its public version), and require-hashes, with a pinned or missing entry.
- **Edge cases covered:** an empty pinned hash list, and runs that generate hashes without checking them.
- **Callers:** `hashes_for_package` is only called from the four ranking sites in the diff. `archive_policy_for_package` keeps its other callers and behaves the same.
- **Conventions:** no CLAUDE.md file exists in the repo, so there were no project rules to check.

What's left is one inconsistency that existed before this change, plus one minor note. I didn't build the code or run the tests.

2 findings (1 🟣 Pre-existing, 1 🟡 Nit):

1. 🟣 Pre-existing `crates/uv-resolver/src/version_map.rs:865`: Registry files are ranked differently from flat-index files when the declared hash list is empty. version_map.rs adds `.filter(|hashes| !hashes.is_empty())` before `HashComparison::compare` (also at line 927), so it ranks those files `Matched`, while flat_index.rs (lines 214 and 250) passes the list unfiltered and gets `Missing`/`Mismatched`. This difference was already there (old `digests().is_empty()` check vs `requires_validation()`), and the refactor keeps it but makes it visible. Fix: pick one behavior and use it in both files, or add a comment saying why registry ranking treats an empty list as matching.

   Failure scenario: Under `--require-hashes`, take a package version that has no entry in the hash map (hashes_for_package returns Some(&[])). Through a registry index its sdist or wheel is ranked HashComparison::Matched. The same file through `--find-links` is ranked Missing (no advertised hashes) or Mismatched. The two sources then give different compatibility and incompatibility messages for the same package.

2. 🟡 Nit `crates/uv-resolver/src/prioritized_distribution.rs:420`: `HashComparison::compare` is new shared ranking logic with no unit tests. It encodes a subtle rule: an empty expected list never matches (`any` over an empty slice is false), so it gives Mismatched or Missing. Nothing pins that rule, and it is the security-relevant half of the old `ArchiveHashPolicy::Any::matches` (`!required.is_empty() && ...`). Fix: add unit tests for each branch (None, empty advertised, Some(&[]) with non-empty advertised, overlap, no overlap).

   Failure scenario: A later change, for example rewriting the guard as `expected.is_empty() || ...` to 'simplify', would quietly turn Some(&[]) into Matched in flat-index ranking. Under --require-hashes, files with no pinned hash would then rank as matched, and no test would fail.