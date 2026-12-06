## 🟢 Right shape.

Ready for `/punchcard`. The commit removes a home-made copy of git's "is this stat-dirty file really changed" check and lets git make that call itself, against a private copy of the index.

| # | Check | Assessment | Location |
|---|---|---|---|
| 1 | 🟢 **LAYER** | Git now makes the content-equality call for stat-dirty entries. `changed_in` no longer parses raw mode/sha fields or shells out to `hash-object`. | `src/git.rs:941` |
| 2 | 🟢 **HOME** | All git runs still go through one door, `git_with`. It adds `READ_ONLY` to every call, and the `GIT_INDEX_FILE` override is an optional parameter instead of a second `Command` builder. | `src/git.rs:702` |
| 3 | 🟢 **HOUSE** | The index location comes from `rev-parse --git-path`, the same lookup `rebasing` already uses, instead of a hard-coded `.git/index`. | `src/git.rs:945` |
| 4 | 🟢 **SCOPE** | Single-purpose diff: only `src/git.rs`, rewriting `changed_in`, a small `git_with` split, and one test. Both `changed_in` callers in `Review::list` are unchanged. | `src/git.rs:328` |

```rust
// 🟢 IN PR — src/git.rs:946 (git refreshes a private copy; worktree index never written)
    let out = if std::fs::copy(root.join(index), &copy).is_ok() {
        let refresh = [&["-c", "diff.autoRefreshIndex=true"][..], raw].concat();
        let out = git_with(root, &refresh, Some(&copy));
        drop(std::fs::remove_file(&copy));
        out?
    } else {
```