## 🟡 Ship with care.

Mergeable as is; both findings are non-blocking design and test gaps worth closing before or right after merge.

| # |  | What | Where |
|---|---|---|---|
| 1 | 🟡 DESIGN | Duplicated quote-and-escape scanner across both Link splitters | `src/requests/utils.py:965` |
| 2 | 🟡 DESIGN | The new backslash-escape branches have no test | `src/requests/utils.py` |

---

### 🟡 1 · Duplicated quote-and-escape scanner across both Link splitters

`src/requests/utils.py:965` · Any future change to Link quoted-string rules must be applied in two separate loops, or entry splitting and parameter splitting will silently disagree on what is inside quotes.

`_parse_header_links_params` at `src/requests/utils.py:965` implements the quote-and-escape state machine for semicolon splitting:

```python
def _parse_header_links_params(value: str) -> list[str]:
    """Split Link header parameters without splitting quoted values."""
    params: list[str] = []
    start = 0
    in_quotes = False
    escaped = False

    for index, char in enumerate(value):
        if escaped:                        # ← quote/escape state machine (copy 1)
            escaped = False
        elif char == "\\" and in_quotes:
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes
        elif char == ";" and not in_quotes:
            params.append(value[start:index])
            start = index + 1
```

`_split_link_header_entries` at `src/requests/utils.py:987` repeats the same quote-and-escape state machine for entry splitting:

```python
def _split_link_header_entries(value: str) -> list[str]:
    """Split a Link header value into individual "<url>; params" entries
    without splitting on a ", *<" that occurs inside a quoted parameter
    value (RFC 8288 quoted-strings may contain commas)."""
    entries: list[str] = []
    start = 0
    in_quotes = False
    escaped = False
    length = len(value)
    index = 0

    while index < length:
        char = value[index]
        if escaped:                        # ← same state machine (copy 2)
            escaped = False
        elif char == "\\" and in_quotes:
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes
        elif char == "," and not in_quotes:
```

> 🔧 **Fix:** one place owns the quoted-string and escape scanning rule for Link headers; entry splitting and parameter splitting still preserve `=`, `;`, and `, *<` inside quoted values.

---

### 🟡 2 · The new backslash-escape branches have no test

`src/requests/utils.py` changes, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| escaped quote before `;` in a quoted parameter | `'<http:/.../front.jpeg>; title="a\\";b"; rel="next"'` | `[{"url": "http:/.../front.jpeg", "title": 'a\\";b', "rel": "next"}]` |
| escaped quote before `,<` in a quoted parameter | `'<http:/.../front.jpeg>; title="a\\",<b"; rel="next"'` | `[{"url": "http:/.../front.jpeg", "title": 'a\\",<b', "rel": "next"}]` |
| escaped backslash before the closing quote | `'<http:/.../front.jpeg>; title="a\\\\"; rel="next"'` | `[{"url": "http:/.../front.jpeg", "title": 'a\\\\', "rel": "next"}]` |

> 🔧 **Fix:** each row has a test that goes red with the change reverted; the existing Link header tests keep passing.
