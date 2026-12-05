## 🟡 Right shape, notes #1.

This can merge without a design rework. One non-blocking note: before merge, put the duplicated quoted-string scanner into a single helper.

### 🟡 1 · Two new scanners each carry their own copy of the quoted-string rules

`src/requests/utils.py:987` · *Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Steve McConnell (*Code Complete*).

The rules for RFC 8288 quoted-strings now live in two places in `utils.py`. Those rules are: a `"` toggles quoting, and a `\` inside quotes escapes the next character. Whoever next changes how `Link` values are tokenized has to change both scanners the same way. If they change only one, the entry split and the parameter split quietly start disagreeing about where a quoted value ends. Both scanners exist for the same reason and would change for the same reason, so this is real duplication, not two functions that merely look alike. The code is cold and only used inside this file, so it stays a note rather than a blocker.

In `src/requests/utils.py:965`, the parameter splitter tracks quote and escape state:

```python
def _parse_header_links_params(value: str) -> list[str]:
    ...
    in_quotes = False
    escaped = False
    for index, char in enumerate(value):
        if escaped:
            escaped = False
        elif char == "\\" and in_quotes:      # ← escape rule, copy 1
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes          # ← quote toggle, copy 1
        elif char == ";" and not in_quotes:
```

In `src/requests/utils.py:987`, the entry splitter repeats the same rules. The only differences are the separator and a check for a following `<`:

```python
def _split_link_header_entries(value: str) -> list[str]:
    ...
        if escaped:
            escaped = False
        elif char == "\\" and in_quotes:      # ← escape rule, copy 2
            escaped = True
        elif char == '"':
            in_quotes = not in_quotes          # ← quote toggle, copy 2
        elif char == "," and not in_quotes:
            lookahead = index + 1              # ← the only real difference: ", *<" lookahead
```

> 🧭 **Alternative:** Replace both functions with one private `_split_outside_quotes(value, sep)` that owns the quote and escape state. Give it an optional `boundary` predicate so the entry split can require `", *<"` without a second copy of the state machine. `parse_header_links` then calls it twice: once with `","` plus the `<` lookahead, and once with `";"`. Every test case this PR adds to `tests/test_utils.py::test_parse_header_links` must keep passing unchanged.