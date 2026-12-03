## 🟡 Ship with care.

Nothing here has to block the merge. Still, #1 is worth fixing in this PR: a single stray `"` in one link now silently deletes every link that follows it, where `main` used to keep them.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | One stray quote now swallows every later link in the header | `src/requests/utils.py:1004` |
| 2 | 🟡 DESIGN | The quoted-string rule is hand-written twice | `src/requests/utils.py:965` |
| 3 | 🟡 DESIGN | The escape and unbalanced-quote paths have no test | `src/requests/utils.py` |

---

### 🟡 1 · One stray quote now swallows every later link in the header

`src/requests/utils.py:1004` · When a server sends a malformed Link header, `r.links` loses `next`/`prev` entries without any error, so pagination clients just stop.

The new entry splitter at `src/requests/utils.py:1004` treats any `"` as the start of a quoted string, even one in the middle of a token. After that it ignores every `,` until another `"` appears:

```python
        elif char == '"':
            in_quotes = not in_quotes   # ← a lone '"' inside a token flips state for the rest of the header
        elif char == "," and not in_quotes:
```

I ran the same header through both trees:

```pycon
>>> parse_header_links('<a>; rel="next"; title=foo"bar, <b>; rel="prev"')
# main
[{'url': 'a', 'rel': 'next', 'title': 'foo"bar'}, {'url': 'b', 'rel': 'prev'}]
# this PR
[{'url': 'a', 'rel': 'next', 'title': 'foo"bar, <b>; rel="prev'}]
```

The parameter splitter at line 977 has the same failure inside a single link. With `'<a>; title="x; rel=next'`, `main` returns `rel: next` and this PR folds it into `title`. On `main`, one malformed parameter cost you that parameter. Now it costs you everything after it, and no error is raised at any point. This is still a design fault rather than a stylistic one. RFC 8288 only allows a quoted-string to begin at the start of a parameter value. The scanner applies quote state anywhere in the header, so the damage from one bad byte is no longer limited to that byte's parameter.

> 🔧 **Fix:** Quote state should only start where a parameter value starts, and an unterminated quote should cost at most its own parameter or link. Valid quoted `,<`, `;` and `=` values must keep parsing the way the new tests expect.

---

### 🟡 2 · The quoted-string rule is hand-written twice

`src/requests/utils.py:965` · The next person to fix quoting will have to change two copies of the same rule and keep them in step, and finding #1 is already that kind of fix.

The parameter splitter, in `_parse_header_links_params` at `src/requests/utils.py:965`:

```python
def _parse_header_links_params(value: str) -> list[str]:
    """Split Link header parameters without splitting quoted values."""
    params: list[str] = []
    start = 0
    in_quotes = False
    escaped = False
```

The entry splitter, in `_split_link_header_entries` at `src/requests/utils.py:987`, carries the same state and the same escape rules:

```python
def _split_link_header_entries(value: str) -> list[str]:
    """Split a Link header value into individual "<url>; params" entries
    without splitting on a ", *<" that occurs inside a quoted parameter
    value (RFC 8288 quoted-strings may contain commas)."""
    entries: list[str] = []
    start = 0
    in_quotes = False
    escaped = False
```

The commit message says it will "reuse the same quote-tracking approach", but the code copies it instead of sharing it. Both copies define where a quoted-string starts, how `\` escapes, and when a separator counts. Only the separator differs between them, and each copy can drift from the other independently.

> 🔧 **Fix:** Exactly one place in the code should define what counts as "inside a quoted-string", and both splitters should use it. All the existing and new `test_parse_header_links` cases must keep passing.

---

### 🟡 3 · The escape and unbalanced-quote paths have no test

`src/requests/utils.py` adds escape tracking and quote-state branches that none of the four new parametrizations reach:

| Case | Input | Expected |
|---|---|---|
| escaped quote inside a quoted value | `'<a>; title="a\"; b"; rel="next"'` | `title` keeps `a\"; b` and `rel` is `next` (`main` dropped `rel`) |
| stray quote in a token, followed by another link | `'<a>; rel="next"; title=foo"bar, <b>; rel="prev"'` | the `b` link with `rel: prev` is still returned |
| unterminated quoted value | `'<a>; title="x; rel=next'` | the decision behind #1 is pinned: later parameters are either kept or deliberately dropped |

> 🔧 **Fix:** Each row needs a test that goes red with the change reverted or the guard removed, and the existing `test_parse_header_links` cases must keep passing.
