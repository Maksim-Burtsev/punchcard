## 🟠 Ship after #1.

Fix #1 before merging: with this change, one stray `"` makes `parse_header_links` merge every later Link entry into one corrupted link. #2 and #3 can go in this PR or a later one.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | A single stray quote now swallows every later Link entry | `src/requests/utils.py:998` |
| 2 | 🟡 DESIGN | Quoted-string rules now live in two scanners, and the value extraction ignores them | `src/requests/utils.py:965` |
| 3 | 🟡 DESIGN | The new splitters have untested branches | `src/requests/utils.py` |

---

### 🔴 1 · A single stray quote now swallows every later Link entry

`src/requests/utils.py:998` · A client that pages through `r.links["next"]` loses `next` and every other link after the first one if a single `"` appears anywhere in the header. Main confined that damage to the entry that contained the quote.

The new entry splitter in `_split_link_header_entries` at `src/requests/utils.py:998` toggles its quote state on every `"`, including those inside the `<URI-reference>`. RFC 8288 does not treat that part as a quoted-string:

```python
    while index < length:
        char = value[index]
        if escaped:
            escaped = False
        elif char == "\\" and in_quotes:
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes          # ← also fires inside <...> and on unterminated quotes
        elif char == "," and not in_quotes:
            lookahead = index + 1
            while lookahead < length and value[lookahead] == " ":
                lookahead += 1
            if lookahead < length and value[lookahead] == "<":
                entries.append(value[start:index])
                start = lookahead + 1
```

Once one quote is left open, no later comma counts as a separator. Everything that follows becomes part of one parameter value. I ran this against both trees:

```pycon
>>> parse_header_links('<https://x.test/search?q="a&page=2>; rel="next", <https://x.test/search?q="a&page=1>; rel="prev"')
# main
[{'url': 'https://x.test/search?q="a&page=2', 'rel': 'next'}, {'url': 'https://x.test/search?q="a&page=1', 'rel': 'prev'}]
# this PR
[{'url': 'https://x.test/search?q="a&page=2', 'rel': 'next", <https://x.test/search?q="a&page=1>; rel="prev'}]
>>> parse_header_links('<https://x.test/p2>; title="oops; rel="next", <https://x.test/p9>; rel="last"')
# main
[{'url': 'https://x.test/p2', 'title': 'oops', 'rel': 'next'}, {'url': 'https://x.test/p9', 'rel': 'last'}]
# this PR
[{'url': 'https://x.test/p2', 'title': 'oops; rel="next", <https://x.test/p9>; rel="last'}]
```

`Response.links` at `src/requests/models.py:1138` keys each link by `rel`. In the first case, `r.links.get("next")` is `None`, so a pagination loop stops silently after page one.

> 🔧 **Fix:** Quote tracking must apply only to parameter values, never inside `<...>`. An unbalanced quote in one entry must not take later entries with it. The four new quoted `=`/`;`/`,<` cases must still parse as they do now.

---

### 🟡 2 · Quoted-string rules now live in two scanners, and the value extraction ignores them

`src/requests/utils.py:965` · The rules for quoted-strings (where a quote starts and ends, and how backslash escapes work) are now written out in two places, and the code that extracts the value applies neither. As a result, an escaped quote comes back to the caller still escaped.

The parameter splitter at `src/requests/utils.py:965`:

```python
def _parse_header_links_params(value: str) -> list[str]:
    """Split Link header parameters without splitting quoted values."""
    params: list[str] = []
    start = 0
    in_quotes = False
    escaped = False

    for index, char in enumerate(value):
        if escaped:
            escaped = False
        elif char == "\\" and in_quotes:
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes
```

The entry splitter at `src/requests/utils.py:998` repeats the same state machine. The commit message for 50064fd3 calls this "reusing the same approach", but the code copies it.

```python
    while index < length:
        char = value[index]
        if escaped:
            escaped = False
        elif char == "\\" and in_quotes:
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes
```

The consumer at `src/requests/utils.py:1050` still extracts the value by stripping characters. It never unescapes, even though `parse_dict_header` already does this through `unquote_header_value`.

```python
            link[key.strip(replace_chars)] = value.strip(replace_chars)
```

I ran this on head: `title="a\";b"` splits correctly but returns `'a\\";b'`, with the backslash still in it. A fix to quoting, such as #1, now has to be made in two scanners and kept consistent with a third place.

> 🔧 **Fix:** One function should own the quoted-string grammar for Link values, and the value it returns should be unescaped the same way `unquote_header_value` does for other headers. The parsed results of the existing tests must stay the same.

---

### 🟡 3 · The new splitters have untested branches

`src/requests/utils.py` adds two hand-written scanners, and the new tests never reach these cases:

| Case | Input | Expected |
|---|---|---|
| escaped quote inside a quoted value | `<http://a>; title="a\";b"; rel="next"` | `title` is `a";b` and `rel` is `next` |
| space-separated entries (the lookahead loop that replaces the old regex's ` *`) | `<http://a>; rel="x", <http://b>; rel="y"` | two links, with `rel` values `x` and `y` |

> 🔧 **Fix:** Each row needs a test that fails when its branch is removed. The existing `test_parse_header_links` cases must keep passing.

---

Out of scope, but worth a look: a parameter with no value (`; foo`, which RFC 8288 allows) still hits `except ValueError: break` and drops every parameter after it, on main and on this branch. That is the same symptom the PR description sets out to fix.
