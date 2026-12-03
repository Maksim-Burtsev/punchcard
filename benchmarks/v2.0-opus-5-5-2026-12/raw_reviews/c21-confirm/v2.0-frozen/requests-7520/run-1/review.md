## 🟡 Ship with care.

Nothing here blocks the merge. Finding #1 is a regression on malformed `Link` headers and should ideally be fixed in this PR. #2 lists the cases the new tests don't reach.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | One stray `"` now swallows every later link, or puts the next link's `rel` on the wrong URL | `src/requests/utils.py:1004` |
| 2 | 🟡 DESIGN | The quote-aware splitters' escape and unbalanced-quote paths have no test | `src/requests/utils.py` |

---

### 🟡 1 · One stray `"` now swallows every later link, or puts the next link's `rel` on the wrong URL

`src/requests/utils.py:1004` · Clients that paginate through `r.links["next"]` either lose the next page or get pointed at the wrong URL when a server sends a single unbalanced `"`. On `main`, that header parsed correctly.

The description only claims the `split("=", 1)` change. The two later commits also replace both the entry split and the parameter split with quote-tracking scanners, so the rules for quoted strings now live in two copies. The entry scanner in `_split_link_header_entries` at `src/requests/utils.py:1004` tracks quotes across the whole value, including the `<URI>` part. Once a quote opens, it never treats a `, <` as an entry boundary again:

```python
        elif char == '"':
            in_quotes = not in_quotes          # ← also toggles inside <...> and on bare-token quotes
        elif char == "," and not in_quotes:
            lookahead = index + 1
            while lookahead < length and value[lookahead] == " ":
                lookahead += 1
            if lookahead < length and value[lookahead] == "<":
                entries.append(value[start:index])
                start = lookahead + 1
                index = lookahead
```

The parameter scanner `_parse_header_links_params` at `src/requests/utils.py:977` runs on the text after the URL and starts with fresh quote state. So the two copies disagree about whether a quote is open. Take a merged entry such as `<…x"y>; rel=prev, <…/3>; rel=next`: the parameter scanner splits it on `;`, and the second `rel` overwrites the first:

```python
        elif char == '"':
            in_quotes = not in_quotes
        elif char == ";" and not in_quotes:
```

I ran this through `Response.links` on both trees. `r` is a fresh `requests.Response()` with `r.headers["Link"]` set to each header:

```pycon
# main
>>> r.headers["Link"] = '<https://a.example/1>; rel=prev; title=6", <https://a.example/3>; rel=next'
>>> r.links.get("next")
{'url': 'https://a.example/3', 'rel': 'next'}
>>> r.headers["Link"] = '<https://a.example/x"y>; rel=prev, <https://a.example/3>; rel=next'
>>> r.links.get("next")
{'url': 'https://a.example/3', 'rel': 'next'}
# this PR
>>> r.headers["Link"] = '<https://a.example/1>; rel=prev; title=6", <https://a.example/3>; rel=next'
>>> r.links.get("next")
None
>>> r.headers["Link"] = '<https://a.example/x"y>; rel=prev, <https://a.example/3>; rel=next'
>>> r.links.get("next")
{'url': 'https://a.example/x"y', 'rel': 'next'}
```

In the second case, the previous page's URL is labelled `next`, so a pagination loop goes backwards instead of stopping.

> 🔧 **Fix:** Quoted strings should be recognised in one place, and that place should treat the `<…>` URI as opaque. A quote that never closes should affect at most its own link entry, as it did on `main`. The four new well-formed cases must keep passing.

---

### 🟡 2 · The quote-aware splitters' escape and unbalanced-quote paths have no test

`src/requests/utils.py` gains two scanners, each with a backslash-escape branch and an open-quote state. None of the added test cases reaches these paths:

| Case | Input | Expected |
|---|---|---|
| escaped quote inside a quoted value | `<https://a.example/1>; title="a\";b"; rel="next"` | `title` keeps the escaped quote and the `;`, and `rel` is `"next"` |
| escaped quote before `, <` inside a quoted value | `<u1>; title="a\", <b"; rel=next, <u2>; rel=prev` | two entries; the second has `rel` `"prev"` |
| unbalanced quote in one entry | `<u1>; rel=prev; title=6", <u2>; rel=next` | the entry for `u2` still comes back with `rel` `"next"` (the behaviour finding #1 asks to restore) |

> 🔧 **Fix:** Each row needs a parametrized case in `test_parse_header_links` that fails if its branch is removed. The existing cases must keep passing.

---

Out of scope, but worth a look: `val.split(";", 1)` at `src/requests/utils.py:1038` still cuts a URL that contains `;` (for example `<https://x/a;v=1>`), and `src/requests/utils.py:1048` still uses `break`, which drops every parameter after one that has no `=`. Both date from before this change.
