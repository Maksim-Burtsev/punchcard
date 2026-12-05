## 🟡 Right shape, notes #1…#2.

You can merge this. Two non-blocking notes: combine the two copies of the quote-scanning loop into one helper, and update the PR description to match the three commits.

The range is `f361ead0..HEAD` (three commits) and touches `src/requests/utils.py` and `tests/test_utils.py`. The description covers only the first commit, the `split("=", 1)` fix. The two later commits add two hand-written character scanners that make `parse_header_links` aware of quoted strings when it splits entries and parameters. Its only in-repo caller is `Response.links` (`src/requests/models.py:1135`).

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN NOTE | Quote/escape scanning loop exists twice in adjacent helpers | `src/requests/utils.py:987` |
| 2 | 🟡 DESIGN NOTE | PR description declares a one-line fix; HEAD ships a quote-aware tokenizer | `src/requests/utils.py:1036` |

---

### 🟡 1 · Quote/escape scanning loop exists twice in adjacent helpers

`src/requests/utils.py:987` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

The diff adds two helpers that both encode the rules for quoted strings: when quoting starts and stops, and how a backslash escapes the next character. The only difference between them is the delimiter they split on. If someone later fixes those rules, for example to handle a backslash outside quotes or an unterminated quote, they must change both loops. If they change only one, entry splitting and parameter splitting will disagree about where a quoted value ends.

Here is the parameter splitter at `src/requests/utils.py:972-981`:

```python
    for index, char in enumerate(value):
        if escaped:
            escaped = False
        elif char == "\\" and in_quotes:      # ← escape rule, copy 1
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes          # ← quote toggle, copy 1
        elif char == ";" and not in_quotes:
            params.append(value[start:index])
            start = index + 1
```

And here is the entry splitter at `src/requests/utils.py:998-1014`, which repeats the same state machine with a `,` + `<` lookahead in the last branch:

```python
    while index < length:
        char = value[index]
        if escaped:
            escaped = False
        elif char == "\\" and in_quotes:      # ← escape rule, copy 2
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes          # ← quote toggle, copy 2
        elif char == "," and not in_quotes:
            lookahead = index + 1
            ...
```

> 🧭 **Alternative:** Write one private scanner, for example `_split_outside_quotes(value, is_boundary)`, that owns the quote and escape state. Give it a small predicate for each delimiter: plain `;` for parameters, and `,` followed by optional spaces then `<` for entries. Both call sites in `parse_header_links` stay the same, and the existing cases in `test_parse_header_links` still cover the behavior. The module already uses the stdlib's quote-aware comma splitter (`from .compat import parse_http_list as _parse_list_header`, `src/requests/utils.py:61`). Neither new helper can use it directly, because it splits on bare commas and has no `;` or `<` lookahead rule. So the gain comes from merging the two new copies, not from switching to that import.

---

### 🟡 2 · PR description declares a one-line fix; HEAD ships a quote-aware tokenizer

`src/requests/utils.py:1036` · *Principle:* **Make every deliberate shortcut say so out loud** — Dave Thomas & Andy Hunt (*The Pragmatic Programmer*), Titus Winters, Tom Manshreck & Hyrum Wright (*Software Engineering at Google*).

Under "Fix", the description says only "`param.split("=")` → `param.split("=", 1)`". At HEAD, though, the public `parse_header_links` also changes how it splits entries and parameters. Commits `b5365206` ("Handle semicolons in quoted Link parameters") and `50064fd3` ("Make link-entry split quote-aware too") are not mentioned. A reviewer or release-note writer who goes by the description won't know that `Response.links` now splits differently whenever a value contains `;` or `,<` inside quotes. They also won't know which scope was chosen and why. For example, the change keeps `.strip()` instead of unquoting with `unquote_header_value`.

This is the change at `src/requests/utils.py:1036-1046`:

```python
    for val in _split_link_header_entries(value):       # ← was re.split(", *<", value); undeclared
        ...
        for param in _parse_header_links_params(params):  # ← was params.split(";"); undeclared
            try:
                key, value = param.split("=", 1)          # ← the only change the description names
```

> 🧭 **Alternative:** Rewrite the "Summary / Fix" section to cover all three commits. Say that entry and parameter splitting now respect quoted strings, list what is still out of scope (no unescaping of quoted values, no `rel` multi-value handling), and update the test count, which still says "6 passed". Alternatively, split the series: ship the `maxsplit` fix as described, and put the tokenizer in its own PR with its own rationale. The code needs no change either way.