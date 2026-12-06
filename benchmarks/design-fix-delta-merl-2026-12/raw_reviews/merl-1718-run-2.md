## 🟡 Right shape, notes #1…#2.

Fine to go to `/punchcard`. Both notes are cold-path internal cleanups you can do before or after merge.

| # | Severity | Issue | Location |
|---|---|---|---|
| 1 | 🟡 **NOTE** | Caller re-runs the whole column lookup to learn a fact the matcher already discarded | `src/app/definition/early.rs:745` |
| 2 | 🟡 **NOTE** | Fallback for unmatched definitions quietly assumes "the only other pattern is an unquoted CTE" | `src/search/sql.rs:775` |

---

### 🟡 1 · Caller re-runs the whole column lookup to learn a fact the matcher already discarded

`sql_table_column` already knows that a column exists in another case and then drops that fact, so `sql_in_file` has to run the full project grep and parent/rename search a second time to get it back (*John Ousterhout, A Philosophy of Software Design*):

```rust
// 🔴 NOW IN PR — src/app/definition/early.rs:745 (App::sql_in_file)
        if found.is_empty()
            && quoted
            && table.is_some_and(|t| !self.sql_column(&a.here, &t, (&a.word, false), 4).is_empty())
        {                                       // ← second full grep + depth-4 recursion
            return Some(self.none_found(format!("no definition for {}", a.word)));
        }
// 🔴 NOW IN PR — src/search/sql.rs:1495 (sql_table_column)
        .or_else(|| found.first().filter(|_| !quoted))  // ← "exists in another case" dropped here
```

```rust
// 🟢 TARGET SHAPE (sketch) — one traversal reports exact / other-case / absent;
// unquoted keeps any-case match, quoted other-case keeps answering "no definition"
enum ColumnMatch { Exact(Vec<Candidate>), OtherCase, Absent }   // proposed
fn sql_column(&self, here: &Path, table: &str, asked: (&str, bool), depth: usize) -> ColumnMatch
// ...
```

---

### 🟡 2 · Fallback for unmatched definitions quietly assumes "the only other pattern is an unquoted CTE"

`sql_defines_quoted` keeps its own copy of the CREATE / RENAME TO shapes and treats anything else as an unquoted spelling of `word`. That holds only while `def_patterns`' third arm stays an unquoted `sql_cte`, so adding a pattern later would silently fold it the wrong way (*John Ousterhout, A Philosophy of Software Design*; *Martin Fowler, Refactoring*):

```rust
// 🔴 NOW IN PR — src/search/sql.rs:775 (sql_defines_quoted)
    let spelled = Regex::new(&head)
        .expect("a valid pattern")
        .captures(decl)
        .and_then(|c| c.get(1).or_else(|| c.get(2)))
        .map_or(word, |m| m.as_str());          // ← any non-CREATE/RENAME hit folds as unquoted
// 🔴 NOW IN PR — src/search/defs.rs:184 (def_patterns, Kind::Sql)
                sql_cte(word),                  // ← the implicit third shape the fallback relies on
```

```rust
// 🟢 TARGET SHAPE (sketch) — the CTE fold is named, not a default; unknown shapes stay as they are
let spelled = captures_of_head(decl)            // proposed: CREATE / RENAME TO as today
    .or_else(|| cte_spelling(decl, word));      // proposed: keyed on search::sql_cte(word)
// ... a hit matching neither keeps today's pre-fix "don't filter" posture
```