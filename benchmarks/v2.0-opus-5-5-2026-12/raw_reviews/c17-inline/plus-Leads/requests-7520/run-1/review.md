## 🟠 Ship after #1.

Finding #1 must be fixed before merge. With this change, one stray `"` in a Link header makes `r.links` drop links or pin a `rel` on the wrong URL, where `main` parsed them correctly. #2 and #3 can land in this PR or follow it.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | One unbalanced quote now swallows every following link and can map `rel="next"` to the wrong URL | `src/requests/utils.py:1004` |
| 2 | 🟡 DESIGN | The quote/escape state machine now exists twice, so every fix to it must be made twice | `src/requests/utils.py:972` |
| 3 | 🟡 DESIGN | The escape and unbalanced-quote branches have no test | `src/requests/utils.py` |

---

### 🔴 1 · One unbalanced quote now swallows every following link and can map `rel="next"` to the wrong URL

`src/requests/utils.py:1004` · If a server sends a `"` inside `<…>` or in an unquoted token, anyone reading `Response.links` (for example, a paginator following `links["next"]`) loses links or gets the wrong target.

The new entry splitter at `src/requests/utils.py:1004` toggles quote state on every `"` across the whole header, including inside the `<URI>` part, where quoted-strings cannot occur:

```python
        elif char == '"':
            in_quotes = not in_quotes          # ← also fires inside <...> and in bare tokens
        elif char == "," and not in_quotes:
```

Once the state flips, no later `, <` counts as a separator. The rest of the header falls into the current entry, and `parse_header_links` (`src/requests/utils.py:1036`) never sees the later links. `Response.links` keys the result by `rel`, so the surviving entry can take the wrong one. I ran the same input against both trees:

```pycon
>>> r = requests.Response(); r.headers["Link"] = '<http://x/a"b>; rel="prev", <http://x/c>; rel="next"'
>>> r.links   # main
{'prev': {'url': 'http://x/a"b', 'rel': 'prev'}, 'next': {'url': 'http://x/c', 'rel': 'next'}}
>>> r.links   # this PR
{'next': {'url': 'http://x/a"b', 'rel': 'next'}}
```

The same thing happens with malformed parameters. On `main`, `'<http://x/a>; rel=next; title=a"b, <http://x/c>; rel="last"'` gives two links. On this PR it gives one link whose `title` is `'a"b, <http://x/c>; rel="last'`. The PR description promises only to keep `=` in values, yet this change makes the parser strict, by accident, about input `main` handled without trouble.

> 🔧 **Fix:** quote tracking should apply only where a quoted-string can appear (parameter values, never the `<…>` URI). An unterminated quote should not hide later `, <` separators. All four new test cases and the existing `test_parse_header_links` cases must keep passing.

---

### 🟡 2 · The quote/escape state machine now exists twice, so every fix to it must be made twice

`src/requests/utils.py:972` · The next person who changes the quoting rules (and #1 is such a change) has to find and patch both scanners, or they will disagree on the same header.

The parameter splitter, at `src/requests/utils.py:972`:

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

The entry splitter, at `src/requests/utils.py:998`:

```python
    while index < length:
        char = value[index]
        if escaped:
            escaped = False
        elif char == "\\" and in_quotes:
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes
        elif char == "," and not in_quotes:
```

The commit message for `50064fd3` says it will "reuse the same quote-tracking approach", but the code copies it instead. Both functions encode the same RFC 8288 quoted-string rule and differ only in the separator they look for.

> 🔧 **Fix:** the rule for where a quoted-string starts, escapes and ends should live in one place that both the entry split and the parameter split use. The four new test cases should keep passing unchanged.

---

### 🟡 3 · The escape and unbalanced-quote branches have no test

`src/requests/utils.py` adds escape handling and quote-state tracking that no case in `test_parse_header_links` reaches:

| Case | Input | Expected |
|---|---|---|
| escaped quote inside a quoted value | `<http://x/a>; title="a\";b, <c"; rel="next"` | one link, with `title` keeping `;`, `,` and `<`, and `rel == "next"` |
| a `"` inside the URI | `<http://x/a"b>; rel="prev", <http://x/c>; rel="next"` | two links, keyed `prev` and `next` |
| an unterminated quoted value | `<http://x/a>; title="x, <http://x/c>; rel="next"` | the second link is still parsed |

> 🔧 **Fix:** each row needs a test that fails without the matching branch in the new splitters; the existing parametrized cases keep passing.
