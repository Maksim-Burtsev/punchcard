## 🟡 Right shape, notes #1.

Fine to send to `/punchcard`. The one note is that the "quoted name found only in another case" fact is thrown away by the column matcher and then worked out again in the caller with a second full lookup.

---

### 🟡 1 · Caller re-runs the whole column lookup to recover a case miss the matcher already saw

`src/app/definition/early.rs:745` · `sql_table_column` sees an other-case column and drops it, so `sql_in_file` runs the whole `sql_column` lookup again (grep, `INHERITS` parents, renames) to find out what was dropped. That makes the case rule live in two places (*John Ousterhout, A Philosophy of Software Design*; *Kent Beck, Implementation Patterns*):

```rust
// 🔴 NOW IN PR — src/app/definition/early.rs:745 (sql_in_file)
        if found.is_empty()
            && quoted
            && table.is_some_and(|t| !self.sql_column(&a.here, &t, (&a.word, false), 4).is_empty())
        {                                    // ← second full grep + parent/rename walk
            return Some(self.none_found(format!("no definition for {}", a.word)));
        }
// 🔴 NOW IN PR — src/search/sql.rs:1495 (sql_table_column)
        .or_else(|| found.first().filter(|_| !quoted))   // ← other-case hit discarded here
```

```rust
// 🟢 TARGET SHAPE (sketch) — matcher reports the case miss once; unquoted, absent, not-a-table unchanged
pub enum SqlColumn { At(usize), OtherCase, Absent }               // proposed
pub fn sql_table_column(/* … */) -> SqlColumn { /* … */ }
// sql_column carries an `other_case` flag up through parents/renames (proposed)
// sql_in_file: found.is_empty() && other_case → none_found(…)    // 🟢 no second lookup
```

Other checks:
- **Layer:** the reorder in `sql_hits` (`src/app/definition.rs:950`) is in the right place. It strips the quote from the lead before the schema filter, so `sql_same_schema` and `sql_defines_quoted` still only filter hits and don't decide policy.
- **Scope:** the diff does one thing (the #1698 review fixes) and touches only the SQL code, the changelog and the fixtures.