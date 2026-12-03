## 🟠 Ship after #1.

Fix #1 before merging: a single unbalanced quote now wipes out every Link entry after it, where before it only affected its own entry. #2 and #3 can be done in this PR or a follow-up.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | One stray quote now swallows every following Link entry | `src/requests/utils.py:1004` |
| 2 | 🟡 DESIGN | The quoted-string scanner is written twice | `src/requests/utils.py:972` |
| 3 | 🟡 DESIGN | The quote-aware splitters' failure and escape cases have no test | `src/requests/utils.py` |

---

### 🔴 1 · One stray quote now swallows every following Link entry

`src/requests/utils.py:1004` · Any client that reads `r.links` silently loses `next`, `last` and the other links when a server sends one unbalanced `"`. On `main`, that kind of mistake stayed inside the entry that contained it.

The new entry splitter toggles its quote state on every `"` it sees anywhere in the header. It doesn't reset at entry boundaries and doesn't skip the `<…>` URL part:

```python
        elif char == '"':
            in_quotes = not in_quotes   # ← never reset per entry, not skipped inside <url>
        elif char == "," and not in_quotes:
```

The old splitter, `re.split(", *<", value)`, did not track quotes, so a bad entry could not spread to the next one. I ran the same headers through `parse_header_links` on both trees:

```pycon
>>> parse_header_links('<https://a/1>; rel=next; title=5", <https://a/2>; rel=last, <https://a/3>; rel=first')
# main
[{'url': 'https://a/1', 'rel': 'next', 'title': '5'}, {'url': 'https://a/2', 'rel': 'last'}, {'url': 'https://a/3', 'rel': 'first'}]
# this PR
[{'url': 'https://a/1', 'rel': 'next', 'title': '5", <https://a/2>; rel=last, <https://a/3>; rel=first'}]
>>> parse_header_links('<https://a/x"y>; rel=next, <https://a/2>; rel=last')
# main
[{'url': 'https://a/x"y', 'rel': 'next'}, {'url': 'https://a/2', 'rel': 'last'}]
# this PR
[{'url': 'https://a/x"y', 'rel': 'last'}]
```

In the second case, the quote inside the URL also makes the next entry's `rel=last` overwrite `rel=next`. `Response.links` at `src/requests/models.py:1137` keys links by `rel`, so after this change `r.links["next"]` disappears and a pagination loop stops without any error:

```python
            for link in links:
                key = link.get("rel") or link.get("url")
                if key is not None:
                    resolved_links[key] = link
```

> 🔧 **Fix:** A `"` inside `<…>`, or an unterminated quoted string, must affect only its own entry. Entries that `main` split apart must still come out as separate entries. The new cases (a quoted value containing `,<`, `;` or `=`) must keep passing.

---

### 🟡 2 · The quoted-string scanner is written twice

`src/requests/utils.py:972` · The two new helpers hold their own copies of the quote-and-escape state machine, and they differ only in the separator they split on. Fixing #1, or any other quoting rule, means changing both copies the same way.

The parameter splitter is at `src/requests/utils.py:972`:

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

The entry splitter repeats the same states at `src/requests/utils.py:1000`:

```python
        if escaped:
            escaped = False
        elif char == "\\" and in_quotes:
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes
        elif char == "," and not in_quotes:
```

> 🔧 **Fix:** Define the quoted-string rule (where a quote opens, where it closes, and what escaping means) in one place, and have both splitters use it. Every existing `test_parse_header_links` case must keep passing.

---

### 🟡 3 · The quote-aware splitters' failure and escape cases have no test

`src/requests/utils.py` now parses quoted strings itself, and no test covers these cases:

| Case | Input | Expected |
|---|---|---|
| unbalanced quote in a parameter, more entries after it | `<https://a/1>; rel=next; title=5", <https://a/2>; rel=last` | both entries come back, with `rel` `next` and `last` |
| `"` inside the URL | `<https://a/x"y>; rel=next, <https://a/2>; rel=last` | two entries; the first keeps `rel=next` |
| escaped quote before a separator, inside a quoted value | `<https://a/1>; title="a\";b"; rel=next` | one `title` parameter covering the escaped quote and the `;`, plus `rel=next` |
| escaped quote before `,<`, inside a quoted value | `<https://a/1>; title="a\",<b"; rel=next` | a single entry, not split at `,<` |

> 🔧 **Fix:** Each row needs a test that fails without its behavior: the first two rows fail on this branch today, and the escape rows fail if the escape branch is removed. The 9 current `test_parse_header_links` cases must keep passing.
