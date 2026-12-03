## 🟠 Ship after #1.

Fix #1 before merge. The new comma splitter tracks quotes across the whole header, so one stray `"` in a single link now changes every link after it, and that now includes giving `Response.links` the wrong URL. #2 and #3 can be done in this PR or soon after.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | A stray quote in one link now swallows or misroutes every link after it | `src/requests/utils.py:1004` |
| 2 | 🟡 DESIGN | The quoted-string scanner is written twice, next to the one the module already imports | `src/requests/utils.py:972` |
| 3 | 🟡 DESIGN | The quote-escape branches have no test | `src/requests/utils.py` |

---

### 🔴 1 · A stray quote in one link now swallows or misroutes every link after it

`src/requests/utils.py:1004` · A client that pages with `r.links["next"]` / `r.links["prev"]` loses links, or follows the wrong one, when a single entry in the header has an unbalanced `"`. Before this change, that header parsed correctly.

The description only covers the `split("=", 1)` fix. The third commit also replaces `re.split(", *<", …)` with a scanner. That scanner flips quote state on every `"` in the header, including `"` inside the `<URI>` target and inside unquoted tokens, which are not quoted-string positions:

```python
        elif char == '"':
            in_quotes = not in_quotes   # ← also fires inside <...> and bare tokens
        elif char == "," and not in_quotes:
```

Once the state is wrong, no later `, <` is treated as an entry boundary, so the error spreads from one entry into all of its siblings. `Response.links` then keys whatever is left by its last `rel`, at `src/requests/models.py:1137`:

```python
            for link in links:
                key = link.get("rel") or link.get("url")
                if key is not None:
                    resolved_links[key] = link
```

I ran the same inputs through `parse_header_links` at the base and head commits:

```pycon
# main
'<http://a/x"y>; rel="next", <http://b/>; rel="prev"'
   [{'url': 'http://a/x"y', 'rel': 'next'}, {'url': 'http://b/', 'rel': 'prev'}]
'<http://a/>; rel=next; title=it"s, <http://b/>; rel="prev"'
   [{'url': 'http://a/', 'rel': 'next', 'title': 'it"s'}, {'url': 'http://b/', 'rel': 'prev'}]
# this PR
'<http://a/x"y>; rel="next", <http://b/>; rel="prev"'
   [{'url': 'http://a/x"y', 'rel': 'prev'}]
'<http://a/>; rel=next; title=it"s, <http://b/>; rel="prev"'
   [{'url': 'http://a/', 'rel': 'next', 'title': 'it"s, <http://b/>; rel="prev'}]
```

In the first case, `r.links["prev"]` now points at `http://a/x"y` and `"next"` is gone. Nothing raises an error, so the caller has no way to tell that the result is wrong.

> 🔧 **Fix:** Quote state should apply only inside a parameter's quoted-string value, never inside `<…>` or bare tokens. A malformed entry may only damage itself: its siblings must parse as they did on `main`, and the four new quoted-value cases must keep passing.

---

### 🟡 2 · The quoted-string scanner is written twice, next to the one the module already imports

`src/requests/utils.py:972` · Any change to the quoted-string grammar, including the fix for #1, now has to be made in two hand-written loops, and those loops are already structured differently.

The parameter splitter at `src/requests/utils.py:972`:

```python
    for index, char in enumerate(value):
        if escaped:
            escaped = False
        elif char == "\\" and in_quotes:
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes
```

The entry splitter at `src/requests/utils.py:998` repeats the same escape and quote rules with manual indexing:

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

The same module already imports a quote-aware list splitter (`parse_http_list as _parse_list_header`, line 61). It also has `unquote_header_value` (line 475), which removes quoted-pair escapes. Neither new scanner uses `unquote_header_value`, so escaped values keep their backslashes (see #3).

> 🔧 **Fix:** Keep the knowledge of what counts as a quoted string (delimiters, escapes, unescaping) in one place in `utils`, used for both the entry-level and parameter-level splits. All existing `parse_header_links` cases must keep passing.

---

### 🟡 3 · The quote-escape branches have no test

`src/requests/utils.py` adds escape handling (`\\` inside quotes) in both helpers. None of the new cases contains a backslash, so no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| escaped quote, then `;` and `, <` inside a value | `<http://a/>; title="x\";y, <z"; rel="next", <http://b/>; rel="prev"` | two links; `title` is the unescaped `x";y, <z` (head currently returns `x\";y, <z`, with the backslash kept) |
| escaped backslash right before the closing quote | `<http://a/>; title="x\\"; rel="next"` | `title` is `x\`, `rel` is `next` |

> 🔧 **Fix:** Each row has a test that goes red if the escape handling is reverted. The six cases already in `test_parse_header_links` keep passing.

---

What I ran: I compared base and head in scratch worktrees (since removed) using the repo's `.venv`. `tests/test_utils.py -k parse_header_links` passes at head (9 passed). I did not run the full test suite.
