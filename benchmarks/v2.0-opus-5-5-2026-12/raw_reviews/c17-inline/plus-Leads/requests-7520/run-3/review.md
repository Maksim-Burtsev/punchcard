## 🟠 Ship after #1.

Finding #1 must be fixed before merge: one stray `"` in a Link header now makes `Response.links` return wrong data where it used to be correct. #2 and #3 can be fixed in this PR or in a follow-up.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | One unbalanced quote now swallows every later link and puts the wrong URL under `rel` | `src/requests/utils.py:998` |
| 2 | 🟡 DESIGN | The quoted-string scanner exists twice, so every grammar fix must be made in both | `src/requests/utils.py:972` |
| 3 | 🟡 DESIGN | The escaped-quote branch of the new scanners has no test | `src/requests/utils.py` |

---

### 🔴 1 · One unbalanced quote now swallows every later link and puts the wrong URL under `rel`

`src/requests/utils.py:998` · Clients that paginate with `r.links["next"]` / `r.links["last"]` get a missing key or the wrong URL when the server sends a single unbalanced `"`. Before this change, the damage stayed inside one parameter.

The new entry splitter flips `in_quotes` on every `"` it sees. That includes quotes inside the `<…>` URI and inside unquoted tokens, and it never resets the flag at the end of an entry. From that point on, no `, <` counts as an entry separator:

```python
    while index < length:
        char = value[index]
        if escaped:
            escaped = False
        elif char == "\\" and in_quotes:
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes   # ← also fires inside <…> and in unquoted tokens
        elif char == "," and not in_quotes:
```

`_parse_header_links_params` (line 972) has the same flag, so inside the merged entry the `;` separators disappear as well. The later `rel=` then overwrites the first link's `rel`. `Response.links` at `src/requests/models.py:1135` keys on that `rel`:

```python
            links = parse_header_links(header)

            for link in links:
                key = link.get("rel") or link.get("url")
                if key is not None:
                    resolved_links[key] = link
```

I ran the same header through the base and head trees with `r = requests.Response()`:

```pycon
>>> r.headers['Link'] = '<http://a/x"y>; rel="next", <http://a/2>; rel="last"'
>>> r.links
# main
{'next': {'url': 'http://a/x"y', 'rel': 'next'}, 'last': {'url': 'http://a/2', 'rel': 'last'}}
# this PR
{'last': {'url': 'http://a/x"y', 'rel': 'last'}}
```

An unquoted token causes the same failure. `title=a"b, <http://a/2>; rel="last"` comes back as one link whose `title` is `'a"b, <http://a/2>; rel="last'`, and an unterminated `title="…` behaves the same way. On base, both inputs still gave two correct links.

> 🔧 **Fix:** Quote tracking should apply only where the grammar allows a quoted-string, that is, in parameter values and not in the `<…>` URI. An unterminated quote must not cross an entry boundary. Every header the existing `test_parse_header_links` cases cover must parse exactly as it does now.

---

### 🟡 2 · The quoted-string scanner exists twice, so every grammar fix must be made in both

`src/requests/utils.py:972` · The next person to fix the Link quoting rules (#1 is the first such fix) has to find and patch two hand-written state machines that already differ in their loop structure.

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

The entry splitter at `src/requests/utils.py:1000` repeats it:

```python
        if escaped:
            escaped = False
        elif char == "\\" and in_quotes:
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes
        elif char == "," and not in_quotes:
```

The commit message for 50064fd3 says it "reuse[s] the same quote-tracking approach". It actually copies that approach: both functions encode the same quoted-string and escape rules. The two scanners also run one after the other over the same characters, so a fix in only one of them leaves the two passes disagreeing about where a quoted string ends.

> 🔧 **Fix:** Keep the RFC 8288 quoted-string and escape rules in one place that both the entry split and the parameter split use; all current `test_parse_header_links` cases must still pass.

---

### 🟡 3 · The escaped-quote branch of the new scanners has no test

`src/requests/utils.py` adds a `\"` escape branch to both scanners, and none of the four new parametrized cases contains a backslash. If that branch were deleted, no test would catch it.

| Case | Input | Expected |
|---|---|---|
| escaped quote followed by `;` inside a quoted value | `'<http://a/1>; title="a\\"; b"; rel="next", <http://a/2>; rel="last"'` | two links; the first has `rel == "next"` and its `title` keeps `; b` |
| escaped quote followed by `, <` inside a quoted value | `'<http://a/1>; title="a\\", <x"; rel="next"'` | one link with `rel == "next"`, not split into two entries |

> 🔧 **Fix:** Each row needs a test that fails if the escape handling is removed from the scanner; the existing `test_parse_header_links` cases must keep passing.

---

Out of scope, but worth a look: the stored value is still cut out with `value.strip(" '\"")` and is never unescaped. So `title="say \"hi\""` comes back as `say \"hi\` on both base and head, even though the scanner now understands escapes.
