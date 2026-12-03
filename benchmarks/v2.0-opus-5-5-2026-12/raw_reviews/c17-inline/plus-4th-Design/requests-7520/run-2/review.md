## 🟡 Ship with care.

Nothing here blocks the merge. #1 changes how a malformed header is handled, and #2 and #3 are worth fixing in this same PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | One unterminated quote now swallows every later link in the header | `src/requests/utils.py:998` |
| 2 | 🟡 DESIGN | The quoted-string scanner is written out twice, and value extraction ignores the escapes it honours | `src/requests/utils.py:972` |
| 3 | 🟡 DESIGN | The escape and unterminated-quote paths have no test | `src/requests/utils.py` |

---

### 🟡 1 · One unterminated quote now swallows every later link in the header

`src/requests/utils.py:998` · Callers of `Response.links` lose the `next`/`last` entries whenever an earlier parameter has an unclosed `"`. Before this change, the parser dropped only the broken parameter.

The new entry splitter in `_split_link_header_entries` at `src/requests/utils.py:998` turns on `in_quotes` at the stray quote. It never turns it off again, so every `, <` separator after that point is ignored:

```python
    while index < length:
        char = value[index]
        if escaped:
            escaped = False
        elif char == "\\" and in_quotes:
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes          # ← stray quote: stays True to the end
        elif char == "," and not in_quotes:
            ...
        index += 1

    entries.append(value[start:])              # ← in_quotes is still True here and is dropped
    return entries
```

`Response.links` at `src/requests/models.py:1135` keys each entry by `rel`, so the swallowed link disappears from the dict without any error. I ran the same header through both trees:

```pycon
>>> parse_header_links('<http://a>; rel=next; title="unterminated, <http://b>; rel=last')
# main
[{'url': 'http://a', 'rel': 'next', 'title': 'unterminated'}, {'url': 'http://b', 'rel': 'last'}]
# this PR
[{'url': 'http://a', 'rel': 'next', 'title': 'unterminated, <http://b>; rel=last'}]
```

At the end of the scan the splitter knows the quote was never closed, and it discards that knowledge. A paginating client then finds no `last` link at all.

> 🔧 **Fix:** An unterminated quote must not hide later link entries. Either fall back to the old unquoted split, or end the quoted region at the bad parameter. Well-formed headers and the four new test cases must keep parsing as they do now.

---

### 🟡 2 · The quoted-string scanner is written out twice, and value extraction ignores the escapes it honours

`src/requests/utils.py:972` · The `"`/`\` state machine now lives in two places, so the next quoting fix (#1 is one) has to be made twice. Meanwhile the values come out still escaped.

The parameter splitter `_parse_header_links_params` has this loop at `src/requests/utils.py:972`:

```python
    for index, char in enumerate(value):
        if escaped:
            escaped = False
        elif char == "\\" and in_quotes:
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes
        elif char == ";" and not in_quotes:
            params.append(value[start:index])
            start = index + 1
```

The entry splitter repeats the same four branches at `src/requests/utils.py:998` (shown in #1). Only the separator differs. The commit message says it "reuse[s] the same quote-tracking approach", but it is a copy.

Both splitters accept `\"` as an escape. The value itself is still extracted at `src/requests/utils.py:1050` with `value.strip(replace_chars)`, which never unescapes. Running both trees on the same header:

```pycon
>>> parse_header_links('<http://a>; rel=next; title="x\\"; y=z"; foo=bar')
# main
[{'url': 'http://a', 'rel': 'next', 'title': 'x\\', 'y': 'z', 'foo': 'bar'}]
# this PR
[{'url': 'http://a', 'rel': 'next', 'title': 'x\\"; y=z', 'foo': 'bar'}]
```

The split is now correct, but the returned value still contains the backslash. `unquote_header_value` at `src/requests/utils.py:475` in this module already unquotes `\"`.

> 🔧 **Fix:** Keep the quoted-string grammar (where quotes start and end, and what escapes) in one place that both splitters use. A value that contains `\"` should come back unescaped, and existing unquoted values must not change.

---

### 🟡 3 · The escape and unterminated-quote paths have no test

`src/requests/utils.py` adds two parsers, and none of the new parametrizations reach these cases:

| Case | Input | Expected |
|---|---|---|
| escaped quote inside a quoted value | `<http://a>; title="x\"; y=z"; rel=next` | one `title` parameter, with `rel` kept as `next` |
| escaped quote before a `, <` in the entry splitter | `<http://a>; title="a\",<b"; rel=next` | a single link whose `title` contains the comma |
| unterminated quote followed by another link | `<http://a>; rel=next; title="x, <http://b>; rel=last` | the `http://b` link with `rel=last` is still returned (see #1) |

> 🔧 **Fix:** Each row needs a test that goes red when the `escaped` branches or the unterminated-quote handling are removed. The existing `test_parse_header_links` cases must keep passing.

---

Out of scope, but look at it: a URL that contains `;` inside `<…>` (for example `<http://a;v=1>`) is still split at the first `;` by `val.split(";", 1)`. That bug predates this change.
