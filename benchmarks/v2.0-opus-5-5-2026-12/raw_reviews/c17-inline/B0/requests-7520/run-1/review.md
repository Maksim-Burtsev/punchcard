## 🟡 Ship with care.

Nothing here blocks the merge. Finding #1 is a regression on malformed headers and should be fixed in this PR, and #2 is the test coverage that goes with it.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | One stray quote now swallows every later link, including `rel="next"` | `src/requests/utils.py:1004` |
| 2 | 🟡 DESIGN | The new quote-aware splitting has no test for escapes or an unclosed quote | `src/requests/utils.py` |

---

### 🟡 1 · One stray quote now swallows every later link, including `rel="next"`

`src/requests/utils.py:1004` · If a server sends a `Link` header with an unbalanced `"` in one parameter, every link after it disappears from `Response.links`, and the caller gets no signal that anything went wrong.

The new entry splitter flips `in_quotes` on each `"` and never checks the state again. If a quote is never closed, no later `, <` is treated as a separator, and the rest of the header ends up in the final entry:

```python
        elif char == '"':
            in_quotes = not in_quotes   # ← an unclosed quote stays True to end of string
        elif char == "," and not in_quotes:
            lookahead = index + 1
            while lookahead < length and value[lookahead] == " ":
                lookahead += 1
            if lookahead < length and value[lookahead] == "<":
                entries.append(value[start:index])
                start = lookahead + 1
                index = lookahead
        index += 1

    entries.append(value[start:])   # ← returned silently, in_quotes never inspected
```

`Response.links` at `src/requests/models.py:1135` builds its keys from `rel`. A `next` link that was folded into the previous entry's `title` therefore never gets a key, and pagination loops stop early without an error. I ran the same header through both trees:

```pycon
>>> v = '<https://a/1>; rel="prev"; title="5" long", <https://a/2>; rel="next"'
# main
>>> utils.parse_header_links(v)
[{'url': 'https://a/1', 'rel': 'prev', 'title': '5" long'}, {'url': 'https://a/2', 'rel': 'next'}]
# this PR
>>> utils.parse_header_links(v)
[{'url': 'https://a/1', 'rel': 'prev', 'title': '5" long", <https://a/2>; rel="next'}]
```

On `main`, a bad parameter damaged only its own link. With this change, it damages the whole header.

> 🔧 **Fix:** When a splitter reaches the end of its input with a quote still open, it must not silently merge the rest of the header into one entry. Contain the damage to the link that has the bad quote, or report the problem. Every well-formed case in the current parametrization must keep passing.

---

### 🟡 2 · The new quote-aware splitting has no test for escapes or an unclosed quote

`src/requests/utils.py` adds two quote- and escape-tracking splitters. The four new test cases have no backslash in them and no unclosed quote, so none of these cases is tested:

| Case | Input | Expected |
|---|---|---|
| escaped quote followed by `;` inside a value | `<u>; title="a\";b"; rel="next"` | one `title` parameter, and `rel` is `"next"` |
| escaped quote followed by `, <` inside a value | `<u>; title="a\", <v>"; rel="next"` | a single link with `rel` `"next"` |
| unclosed quote in an earlier link | `<a>; title="x, <b>; rel="next"` | the second link stays reachable, or the error is reported (see #1) |

> 🔧 **Fix:** Each row has a test that fails if its branch is removed, and the existing `test_parse_header_links` cases keep passing.

---

Out of scope: the parser now recognizes `\"` escapes but still returns values with the backslashes in them (`it\"s ok`). `main` does the same, while `unquote_header_value` already exists in the same module.
