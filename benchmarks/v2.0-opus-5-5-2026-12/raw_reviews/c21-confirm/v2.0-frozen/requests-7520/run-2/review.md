## 🟡 Ship with care.

Nothing here blocks the merge, but #1 is a regression. A stray `"` in a Link header now merges two links into one and puts the wrong URL under a `rel` key. Fix it in this PR, along with #2 and #3, which make it cheaper to fix and keep it from coming back.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | A stray `"` now swallows every link after it and pairs the wrong URL with a `rel` | `src/requests/utils.py:1004` |
| 2 | 🟡 DESIGN | The quoted-string rules are written out twice, in two separate scanners | `src/requests/utils.py:972` |
| 3 | 🟡 DESIGN | The new quote-aware splitting has no test for escapes or unbalanced quotes | `src/requests/utils.py` |

---

### 🟡 1 · A stray `"` now swallows every link after it and pairs the wrong URL with a `rel`

`src/requests/utils.py:1004` · Clients that read `Response.links["last"]` or `["next"]` from a slightly malformed Link header now get the wrong URL. Before this change they got the right one.

The new entry splitter at `src/requests/utils.py:1004` flips its quote state on every `"` it sees. That includes a `"` inside the `<URI>` and an unbalanced one in an unquoted value. It never learns that `<…>` is not quoted-string territory:

```python
        elif char == '"':
            in_quotes = not in_quotes   # ← toggles inside <...> and on unmatched quotes too
        elif char == "," and not in_quotes:
```

Once the state is stuck at "inside quotes", nothing later in the header can split. The rest of the header becomes one entry, and later parameters overwrite earlier ones. `Response.links` at `src/requests/models.py:1138` then files that merged dict under whichever `rel` came last:

```python
                key = link.get("rel") or link.get("url")
```

I ran `parse_header_links` from the base tree and the head tree on the same inputs:

```pycon
# main
>>> parse_header_links('<https://x/"1>; rel="next", <https://x/2>; rel="last"')
[{'url': 'https://x/"1', 'rel': 'next'}, {'url': 'https://x/2', 'rel': 'last'}]
>>> parse_header_links('<https://x/1>; rel="next"; title=5", <https://x/2>; rel="last"')
[{'url': 'https://x/1', 'rel': 'next', 'title': '5'}, {'url': 'https://x/2', 'rel': 'last'}]
# this PR
>>> parse_header_links('<https://x/"1>; rel="next", <https://x/2>; rel="last"')
[{'url': 'https://x/"1', 'rel': 'last'}]
>>> parse_header_links('<https://x/1>; rel="next"; title=5", <https://x/2>; rel="last"')
[{'url': 'https://x/1', 'rel': 'next', 'title': '5", <https://x/2>; rel="last'}]
```

In the first case, `links["last"]` now points at page 1 and `links["next"]` is gone. Neither input is strictly RFC 8288 compliant. The old parser handled both, though, so this is lost tolerance for headers seen in the wild, and the failure is silent.

> 🔧 **Fix:** A `"` only starts quoted-string state in a parameter value, never inside `<…>`. One unbalanced quote may cost its own entry, but the entries after it must still parse. Every well-formed case in the current table must still pass.

---

### 🟡 2 · The quoted-string rules are written out twice, in two separate scanners

`src/requests/utils.py:972` · The next fix to how Link headers handle quotes, including #1, has to be made in two places, and it is easy to fix only one.

The parameter splitter at `src/requests/utils.py:972`:

```python
    for index, char in enumerate(value):
        if escaped:
            escaped = False
        elif char == "\\" and in_quotes:
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes
        elif char == ";" and not in_quotes:
```

The entry splitter repeats the same escape and quote handling at `src/requests/utils.py:1000`:

```python
        if escaped:
            escaped = False
        elif char == "\\" and in_quotes:
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes
        elif char == "," and not in_quotes:
```

The two copies differ only in the separator they split on. They also share the bug in #1, so that fix has to land in both. The second copy was added by the third commit, which copied the first.

> 🔧 **Fix:** The quoted-string rules (escapes, quote toggling, and the `<…>` exclusion from #1) live in one place, used for both the `,` and `;` splits. The current table cases keep their results.

---

### 🟡 3 · The new quote-aware splitting has no test for escapes or unbalanced quotes

`src/requests/utils.py` gains two scanners whose escape and recovery paths no test reaches. The four new cases only cover well-formed `=`, `;` and `,<` inside balanced quotes.

| Case | Input | Expected |
|---|---|---|
| an escaped quote inside a quoted value | `<a>; title="x\"; y"; rel="next"` | one link with `rel == "next"`; the escaped `"` does not end the string |
| a `"` inside the URI | `<https://x/"1>; rel="next", <https://x/2>; rel="last"` | two links, each keeping its own `rel` |
| an unbalanced quote in an unquoted value | `<https://x/1>; rel="next"; title=5", <https://x/2>; rel="last"` | the second link is still returned with `rel == "last"` |

> 🔧 **Fix:** Each row has a `test_parse_header_links` case that pins the expected result. The six cases that were there before still pass.

---

Out of scope, but look at this: quoted values are never unescaped, before or after this change. `title="a\"b"` comes back as `a\"b`.

I did not post anything or run the full suite. I ran `test_parse_header_links` on the head tree and all 9 cases passed. The "main" and "this PR" outputs above come from running the same inputs through the base and head trees.
