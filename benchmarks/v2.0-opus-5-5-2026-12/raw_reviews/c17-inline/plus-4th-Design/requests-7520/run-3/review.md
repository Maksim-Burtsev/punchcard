## 🟠 Ship after #1.

Finding #1 has to be fixed before merge: one stray `"` in a `Link` header now merges every later link into the one before it, so `r.links` can quietly hand back the wrong URL under the wrong `rel`. Finding #2 (missing tests) can be closed in the same PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | An unbalanced quote swallows every following link and relabels its URL | `src/requests/utils.py:1004` |
| 2 | 🟡 DESIGN | The new escape handling has no test | `src/requests/utils.py` |

---

### 🔴 1 · An unbalanced quote swallows every following link and relabels its URL

`src/requests/utils.py:1004` · A client that paginates with `r.links` against a server whose header contains one stray `"` loses `next`, and `prev` now points at the next page.

The new entry splitter flips `in_quotes` on every `"` it sees. That includes a `"` inside a `<url>` and a quote that is never closed. Once the flag is stuck on, no later `, <` counts as an entry boundary. The function reaches the end of the input still "inside quotes" and returns as though nothing went wrong. Here is the loop in `_split_link_header_entries` at `src/requests/utils.py:1004`:

```python
        elif char == '"':
            in_quotes = not in_quotes          # ← a '"' inside <url> or an unclosed value flips this for the rest of the header
        elif char == "," and not in_quotes:
            lookahead = index + 1
            while lookahead < length and value[lookahead] == " ":
                lookahead += 1
            if lookahead < length and value[lookahead] == "<":
                entries.append(value[start:index])
```

The merged entry then reaches `_parse_header_links_params`, which starts with a fresh quote state. It splits the second link's `rel="prev"` back out as a parameter of the first link, and that overwrites `rel="next"`. `Response.links` at `src/requests/models.py:1137` then files the dict under whichever `rel` was written last:

```python
            for link in links:
                key = link.get("rel") or link.get("url")
                if key is not None:
                    resolved_links[key] = link
```

I ran the same header through `Response.links` in both trees:

```pycon
>>> r = requests.Response()
>>> r.headers['Link'] = '<https://api.example.com/items?page=2&q="a>; rel="next", <https://api.example.com/items?page=1>; rel="prev"'
>>> r.links
# main
{'next': {'url': 'https://api.example.com/items?page=2&q="a', 'rel': 'next'}, 'prev': {'url': 'https://api.example.com/items?page=1', 'rel': 'prev'}}
# this PR
{'prev': {'url': 'https://api.example.com/items?page=2&q="a', 'rel': 'prev'}}
```

An unclosed quoted value fails the same way. `<http://a>; title="oops; rel="next", <http://b>; rel="prev"` gave two links on main. On this PR it gives one link whose `title` holds the rest of the header. This header is untrusted server input that main tolerated. The new parser lets one malformed field spill into the entries after it instead of failing only inside that field.

> 🔧 **Fix:** a quote that is unbalanced or sits inside `<…>` must not carry quote state across an entry boundary, so main's output for these headers is kept. Quoted `,<` and `;` inside a properly closed value must still stay inside that value, and each of these malformed headers needs a test that goes red without the fix.

---

### 🟡 2 · The new escape handling has no test

Both new splitters in `src/requests/utils.py` add an `escaped` branch for `\"` inside a quoted value. None of the four new parametrizations contain a backslash, so no test exercises that branch. The cases below were checked against both trees:

| Case | Input | Expected |
|---|---|---|
| escaped quote followed by `;` in a parameter value | `<http://a>; title="a\";b"; rel="next"` | `{"url": "http://a", "title": 'a\\";b', "rel": "next"}`. Main returns `{"url": "http://a", "title": "a\\"}` and drops `rel`. |
| escaped quote followed by `,<` in a parameter value | `<http://a>; title="x\",<y"; rel="next"` | one link, with `title` keeping `,<y` and `rel == "next"` |

> 🔧 **Fix:** each row has a test that goes red when the `escaped` branch is removed. The nine existing `test_parse_header_links` cases (all passing on head) keep passing.

---

Out of scope, but worth a look: the PR description only mentions the `split("=", 1)` change. The two quote-aware splitters came in with later commits, so the description should be updated to cover them.
