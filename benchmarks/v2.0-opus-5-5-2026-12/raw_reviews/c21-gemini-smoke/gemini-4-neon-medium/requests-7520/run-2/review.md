## 🟡 Ship with care.

Mergeable as is; both findings are non-blocking design and test-coverage gaps worth closing in this change or a follow-up.

| # |  | What | Where |
|---|---|---|---|
| 1 | 🟡 DESIGN | Quoted-string scanning is duplicated across the two new Link splitters | `src/requests/utils.py:972` |
| 2 | 🟡 DESIGN | New escape-handling and comma-lookahead branches have no tests | `src/requests/utils.py` |

---

### 🟡 1 · Quoted-string scanning is duplicated across the two new Link splitters

`src/requests/utils.py:972` · Any future change to RFC 8288 quoted-string handling must be applied in two separate loops, or entry splitting and parameter splitting will disagree on quote boundaries for the same `Link` header.

The parameter splitter implements the quote-and-escape state machine at `src/requests/utils.py:972`:

```python
    for index, char in enumerate(value):
        if escaped:                        # ← copy 1 of quoted-string state machine
            escaped = False
        elif char == "\\" and in_quotes:
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes
        elif char == ";" and not in_quotes:
            params.append(value[start:index])
            start = index + 1
```

The entry splitter repeats the same state machine twenty-six lines below at `src/requests/utils.py:998`:

```python
    while index < length:
        char = value[index]
        if escaped:                        # ← copy 2 of quoted-string state machine
            escaped = False
        elif char == "\\" and in_quotes:
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes
        elif char == "," and not in_quotes:
```

> 🔧 **Fix:** one place owns RFC 8288 quoted-string state tracking for `Link` header splitting; existing entry and parameter splitting behavior stays unchanged.

---

### 🟡 2 · New escape-handling and comma-lookahead branches have no tests

`src/requests/utils.py` adds escape tracking and comma lookahead, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| escaped quote before `;` inside a quoted parameter | `'<http:/.../front.jpeg>; title="a\\"b;c"; rel="next"'` | `[{"url": "http:/.../front.jpeg", "title": 'a\\"b;c', "rel": "next"}]` |
| escaped quote before `,<` inside a quoted parameter | `'<http:/.../front.jpeg>; title="a\\"b,<c"; rel="next"'` | `[{"url": "http:/.../front.jpeg", "title": 'a\\"b,<c', "rel": "next"}]` |
| escaped backslash immediately before a closing quote | `'<http:/.../front.jpeg>; title="a\\\\", <http://.../back.jpeg>; rel="next"'` | `[{"url": "http:/.../front.jpeg", "title": 'a\\\\'}, {"url": "http://.../back.jpeg", "rel": "next"}]` |
| comma outside quotes not followed by `<` | `'<http:/.../front.jpeg?a=1,2>; rel="next"'` | `[{"url": "http:/.../front.jpeg?a=1,2", "rel": "next"}]` |

> 🔧 **Fix:** each row has a test that goes red when its branch is removed; the existing link-parsing tests keep passing.
