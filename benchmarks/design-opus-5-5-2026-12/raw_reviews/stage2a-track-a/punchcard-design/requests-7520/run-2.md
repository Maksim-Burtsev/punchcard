## 🟡 Right shape, notes #1.

This can merge. One small, non-blocking cleanup: merge the two copies of the quoted-string scanner into one, either in this PR or right after.

The fix lives in `parse_header_links` (`src/requests/utils.py:1020`), the parser itself. The only caller in `src/requests` is `Response.links` (`src/requests/models.py:1135`), and the change adds no new interface or cache. The PR description covers only the first commit (the `split("=", 1)` change). The diff actually includes three commits; the other two add character scanners for `;` and for `,<`.

---

### 🟡 1 · Quoted-string scanning is copied into two helpers instead of shared

`src/requests/utils.py:987` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

The rules for quoted strings in a Link header now live in two places: how a quote opens or closes, and that a backslash escapes the next character only inside quotes. A future fix to those rules has to be made in both functions, and missing one leaves the `;` and `,` splitters out of sync. The commit message for `50064fd3` says it "Reuse[s] the same quote-tracking approach as the parameter splitter", but the code repeats the logic rather than calling a shared helper.

In `src/requests/utils.py:972`, inside `_parse_header_links_params`:

```python
    for index, char in enumerate(value):
        if escaped:
            escaped = False
        elif char == "\\" and in_quotes:   # ← escape rule, copy 1
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes      # ← quote toggling, copy 1
        elif char == ";" and not in_quotes:
```

The same logic appears 30 lines below, in `src/requests/utils.py:998`, inside `_split_link_header_entries`:

```python
    while index < length:
        char = value[index]
        if escaped:
            escaped = False
        elif char == "\\" and in_quotes:   # ← escape rule, copy 2
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes      # ← quote toggling, copy 2
        elif char == "," and not in_quotes:
```

The two helpers differ only in which character they split on and in the entry splitter's skip-spaces-then-`<` lookahead. Both use the same quote-tracking logic.

> 🧭 **Alternative:** Write one private scanner, for example `_iter_unquoted(value)`, that yields `(index, char)` only for characters outside quotes and holds the `in_quotes`/`escaped` logic in a single place. Then build both splitters on it: the parameter splitter cuts on `;`, and the entry splitter cuts on `,` when the next non-space character is `<`. The current results for all four new test cases in `tests/test_utils.py` must stay the same. While you're there, update the PR description to cover the `;` and `,<` changes as well as the `=` fix.