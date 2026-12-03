## 🟡 Ship with care.

Nothing here blocks the merge. Findings #1 and #2 are cases where the new quote-aware splitting gives wrong results on edge-case headers, and both are worth closing in this PR along with the tests in #3.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | Escaped quotes are honoured when splitting but not when extracting, so the value comes back with a trailing backslash | `src/requests/utils.py:974` |
| 2 | 🟡 DESIGN | One unterminated quote now swallows every link after it | `src/requests/utils.py:1006` |
| 3 | 🟡 DESIGN | The escape and unterminated-quote paths have no test | `src/requests/utils.py` |

---

### 🟡 1 · Escaped quotes are honoured when splitting but not when extracting, so the value comes back with a trailing backslash

`src/requests/utils.py:974` · Anyone reading `r.links` gets a damaged value when a valid quoted string contains `\"`.

The new parameter splitter understands backslash escapes inside quoted strings, at `src/requests/utils.py:974`:

```python
        if escaped:
            escaped = False
        elif char == "\\" and in_quotes:   # ← the splitter knows `\"` does not close the string
            escaped = True
```

The value is still pulled out by the old character strip, at `src/requests/utils.py:1050`. That strip knows nothing about escapes:

```python
            link[key.strip(replace_chars)] = value.strip(replace_chars)   # ← strips the closing `"` and leaves `\`
```

I ran the same valid RFC 8288 header through both trees:

```pycon
# main
>>> parse_header_links(r'<http://a/x>; title="say \"hi; there\""; rel="next"')
[{'url': 'http://a/x', 'title': 'say \\"hi'}]
# this PR
>>> parse_header_links(r'<http://a/x>; title="say \"hi; there\""; rel="next"')
[{'url': 'http://a/x', 'title': 'say \\"hi; there\\', 'rel': 'next'}]
```

The quoted-string grammar is now split between two layers that disagree. The module already has a way to unquote these values: `unquote_header_value` at `src/requests/utils.py:475`, which `parse_list_header` and `parse_dict_header` use.

> 🔧 **Fix:** A quoted parameter value should come back unquoted and unescaped, using the same rules the splitter used to find its end. Unquoted values and the existing `rel=front` style cases should parse exactly as they do today.

---

### 🟡 2 · One unterminated quote now swallows every link after it

`src/requests/utils.py:1006` · A client paginating against a server that sends one malformed quoted value loses the `next` link that follows it.

The old `re.split(", *<", value)` found entry boundaries without knowing about quotes, so a broken parameter could only damage its own entry. The new entry splitter only splits on a comma when it is outside quotes, at `src/requests/utils.py:1006`:

```python
        elif char == "," and not in_quotes:   # ← after a stray `"`, no later comma is a boundary
```

I ran the same header through both trees:

```pycon
# main
>>> parse_header_links('<http://a/x>; title="unterminated, <http://a/y>; rel="next"')
[{'url': 'http://a/x', 'title': 'unterminated'}, {'url': 'http://a/y', 'rel': 'next'}]
# this PR
>>> parse_header_links('<http://a/x>; title="unterminated, <http://a/y>; rel="next"')
[{'url': 'http://a/x', 'title': 'unterminated, <http://a/y>; rel="next'}]
```

The PR description presents the change as a one-line `maxsplit` fix. This loss of error tolerance comes from the two later commits and is not mentioned anywhere.

> 🔧 **Fix:** A malformed quoted value should only affect the entry it appears in. Well-formed quoted values containing `,<`, `;` or `=` should still parse the way the new tests expect.

---

### 🟡 3 · The escape and unterminated-quote paths have no test

`src/requests/utils.py` adds backslash-escape handling to both new splitters and changes how malformed quoting is recovered from. No test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| escaped quote inside a quoted value | `<http://a/x>; title="say \"hi; there\""; rel="next"` | `title` is `say "hi; there"` and `rel` is `next` |
| escaped quote right before a `,<` entry boundary | `<http://a/x>; title="a\"",<http://a/y>; rel=next` | two links, the second with `rel` set to `next` |
| unterminated quote followed by another link | `<http://a/x>; title="unterminated, <http://a/y>; rel="next"` | the second link and its `rel` are still returned |

> 🔧 **Fix:** Each row needs a test that fails with the change reverted, and the existing `test_parse_header_links` cases must keep passing.
