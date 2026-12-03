## 🟠 Ship after #1.

Finding #1 must be fixed before merge: one stray `"` in a Link header now makes `Response.links` point a rel at the wrong URL. #2 and #3 can be fixed in this PR or later.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | A stray quote now merges every later link into one, and `links["last"]` points at the wrong URL | `src/requests/utils.py:987` |
| 2 | 🟡 DESIGN | The quoted-string scanner is copied into two functions | `src/requests/utils.py:965` |
| 3 | 🟡 DESIGN | The escape and unbalanced-quote paths have no test | `tests/test_utils.py` |

---

### 🔴 1 · A stray quote now merges every later link into one, and `links["last"]` points at the wrong URL

`src/requests/utils.py:987` · Code that paginates with `r.links` gets the wrong URL for `last` and no `next` when any earlier part of the header has an unpaired `"`.

The new entry splitter `_split_link_header_entries` at `src/requests/utils.py:987` tracks quote state across the whole header, including the `<URI>` part, where quotes have no special meaning:

```python
        elif char == '"':
            in_quotes = not in_quotes          # ← a raw " inside <...> flips this
        elif char == "," and not in_quotes:    # ← every later ", <" is now ignored
```

With the state stuck at "inside quotes", the rest of the header becomes one entry. `parse_header_links` at `src/requests/utils.py:1044` then splits that entry's parameters on `;`, and the later `rel` overwrites the earlier one:

```python
        for param in _parse_header_links_params(params):
            try:
                key, value = param.split("=", 1)
            except ValueError:
                break

            link[key.strip(replace_chars)] = value.strip(replace_chars)   # ← rel="last" overwrites rel="next"
```

I ran the same input through the base and head trees. The header is `<https://api.example.com/items?q=a"b>; rel="next", <https://api.example.com/items?page=9>; rel="last"`, and the output is `r.links`:

```pycon
# main
{'next': {'url': 'https://api.example.com/items?q=a"b', 'rel': 'next'}, 'last': {'url': 'https://api.example.com/items?page=9', 'rel': 'last'}}
# this PR
{'last': {'url': 'https://api.example.com/items?q=a"b', 'rel': 'last'}}
```

An unquoted token with a quote in it has the same effect: `<a>; title=it"s; rel=next, <b>; rel=last` gave two links on main and gives one link on this PR, and link `b` is lost. These headers do not follow the RFC, but main parsed them correctly. The parser now fails on them silently and attaches a rel to the wrong URL instead of dropping it.

> 🔧 **Fix:** a `"` outside a parameter's quoted-string — in the `<URI>` part or in the middle of a token — must not affect where one link entry ends and the next begins. Every input in the existing `test_parse_header_links` table must keep parsing the same way.

---

### 🟡 2 · The quoted-string scanner is copied into two functions

`src/requests/utils.py:965` · The two copies are already out of step, and any change to the quoting rules has to be made twice.

The parameter splitter at `src/requests/utils.py:965`:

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

The entry splitter at `src/requests/utils.py:997`, which the last commit describes as reusing "the same quote-tracking approach":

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

The two copies already handle `<...>` differently. The parameter splitter only sees text after the URL, but the entry splitter scans the URL too, and that difference causes #1. Fixing #1 means changing both copies in the same way.

> 🔧 **Fix:** RFC 8288's quoted-string rule (escapes, and where quotes count) should live in one place that both splitters use. All the cases now in `test_parse_header_links` must keep passing.

---

### 🟡 3 · The escape and unbalanced-quote paths have no test

`src/requests/utils.py` adds two scanners with backslash-escape handling and quote tracking. None of the four new test cases has a backslash or an unpaired quote:

| Case | Input | Expected |
|---|---|---|
| an escaped quote inside a quoted value | `<a>; title="x\"; y"; rel="next"` | `title` keeps `; y`, and `rel` is `next` |
| an escaped quote before a comma and `<` | `<a>; title="x\", <b"; rel="next", <c>; rel="last"` | two links, `a` and `c` |
| a raw `"` inside the URL, with more entries after it | the header from #1 | `next` and `last` each map to their own URL |
| a `"` in the middle of an unquoted token | `<a>; title=it"s; rel=next, <b>; rel=last` | two links, and `b` keeps `rel=last` |

> 🔧 **Fix:** each row has a test that fails if the escape handling or the entry splitting regresses. The existing `test_parse_header_links` cases keep passing.
