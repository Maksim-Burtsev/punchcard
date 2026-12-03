I found two regressions in this range, both from the quote tracking added in the follow-up commits. The original `maxsplit` fix is correct.

The range has three commits:
- **ea5675b1** does what the description says: `param.split("=")` becomes `param.split("=", 1)`.
- **b5365206** splits parameters with a quote-aware `;` scanner (`_parse_header_links_params`).
- **50064fd3** replaces `re.split(", *<", value)` with a quote-aware scanner (`_split_link_header_entries`).

The description only covers the first commit. It doesn't mention the `;` or `,<` changes, or the risk they add.

### 1. A `"` inside the `<URL>` merges link entries and assigns the wrong `rel` (important)
`src/requests/utils.py:987-1017`. `_split_link_header_entries` tracks `in_quotes` across the whole value, including the `<…>` URL part, where `"` has no quoting meaning. One unpaired `"` in a URL leaves the scanner "inside quotes", so it never finds the following `, <` separator.

I extracted the functions and ran them on the old and new code:
```
'<http://x/a"b>; rel=next, <http://y>; rel=prev'
before: [{'url': 'http://x/a"b', 'rel': 'next'}, {'url': 'http://y', 'rel': 'prev'}]
after:  [{'url': 'http://x/a"b', 'rel': 'prev'}]
```
This is worse than losing data. The second entry's `;` is now outside quotes again, so its `rel=prev` overwrites the first entry's `rel=next`. As a result, `r.links["prev"]` points at the wrong URL and `"next"` disappears. A raw `"` in a URL is technically invalid, but some servers send them, and the old regex handled this case correctly.

**Fix:** skip anything between `<` and `>` when tracking quotes, or only start tracking quotes after the `;` that follows the URL.

### 2. A stray `"` in an unquoted parameter swallows every later link (important)
The same tracking problem applies to slightly malformed parameters:
```
'<http://x/a>; rel=next; title=5"in, <http://y>; rel=prev'
before: [{'url': 'http://x/a', 'rel': 'next', 'title': '5"in'}, {'url': 'http://y', 'rel': 'prev'}]
after:  [{'url': 'http://x/a', 'rel': 'next', 'title': '5"in, <http://y>; rel=prev'}]
```
The old parser recovered from this input; the new one loses every link after the stray quote. A safer approach is to treat `"` as opening a quoted string only when it is the first character of a parameter value (right after `=` and optional whitespace), as RFC 8288 does.

### Minor notes
- **Escapes are left in place.** The scanners honour `\"` but the parsed value isn't unescaped, so `title="a\"b"` comes back as `a\"b`. This doesn't cause a crash, but it's a half-step towards RFC parsing. Either unescape the value or note that escapes are kept.
- **Missing tests.** None of the new tests cover a `"` in a URL or an unbalanced quote, which is where the new code behaves differently from the old.
- **Description.** It should be updated to cover the two follow-up commits, or the PR kept to the one-line `maxsplit` change, which is safe and fully fixes the reported bug.

I didn't run the test suite, as instructed. The results above come from running the old and new `parse_header_links` on their own.
