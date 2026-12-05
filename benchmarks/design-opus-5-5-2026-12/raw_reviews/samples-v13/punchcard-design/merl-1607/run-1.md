Writing up the review: one finding survived the checks, about the hand-copied `App` fields that carry the search to the background thread and back.

## 🟠 Reshape #1 before merge.

Move the search caches into one struct that `App` owns, so new caches travel to the background thread without being listed by hand. Then send it to `/punchcard`.

### 🟠 1 · The background `d` keeps a hand-copied mirror of `App`'s search caches

`src/app/background.rs:45` · Every future cache or input that `goto_definition` uses must also be added by hand to `Caches`, `caches()`, `adopt()` and `Ask`. If someone forgets, the background `App` quietly uses a default or throws the filled cache away, and only a test that compares one fixture annotation in eight would notice.

*Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

<details>
<summary>Evidence</summary>

`src/app/background.rs:45` declares a struct that copies seven fields of `App` (`src/app/mod.rs:366-373`) field by field:

```rust
#[derive(Clone)]
struct Caches {
    external: HashMap<Kind, (Vec<PathBuf>, Paths)>,   // ← mirrors App.external
    walked_roots: HashMap<PathBuf, Paths>,            // ← mirrors App.walked_roots
    node_modules_of: Option<PathBuf>,
    otp: Option<Vec<PathBuf>>,
    c_includes: HashMap<(PathBuf, CMode), Paths>,
    clang_include: std::sync::OnceLock<Option<PathBuf>>,
    c_files: HashMap<CMode, (Paths, Paths)>,
}
```

These fields are copied out at `src/app/background.rs:165` (`caches()`) and copied back at `src/app/background.rs:177` (`adopt()`, e.g. `(self.c_includes, self.clang_include, self.c_files) = (c.c_includes, c.clang_include, c.c_files);`). `Ask` (`:55`) and `Ask::answer` (`:105-116`) do the same for another dozen inputs. The PR's own `AGENTS.md` addition says this out loud: "A field of `App` the search reads travels in `Ask`; a cache it fills comes back in `Told`." In other words, the list of what `d` depends on now lives in a doc rule and four hand-written projections. The only check is `d_answers_every_annotation_in_the_fixtures`, and it compares background and on-the-spot results only when `annotation_line.is_multiple_of(8)`, and only for state the fixtures happen to exercise.

</details>

> 🧭 **Alternative:** Make `Caches` a single field of `App` (`app.caches.external`, …), move it into `Ask` with `std::mem::take`, and assign it back from `Told`. Then delete the field-by-field `caches()`/`adopt()`, so a cache added inside that struct travels automatically. Keep the fixture comparison as a backstop for the inputs `Ask` still copies.