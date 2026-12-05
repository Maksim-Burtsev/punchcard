## 🟠 Reshape #1…#2 before merge.

Moving Pygments to display time is the right direction. Before merge, though, the private marker format needs to stay inside the assertion package, and the exception should stop carrying a second copy of its message.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | A private SOH marker format now travels through public text surfaces, so every plain-text consumer has to strip it | `src/_pytest/assertion/__init__.py:233` |
| 2 | 🟠 RESHAPE | The exception now holds its message twice, and the generic traceback formatter matches the two copies by substring search | `src/_pytest/_code/code.py:1037` |

---

### 🟠 1 · A private SOH marker format now travels through public text surfaces, so every plain-text consumer has to strip it

`src/_pytest/assertion/__init__.py:233` · *Principle:* **Weaken the agreement as distance grows; observable behavior is part of the contract** — Robert C. Martin (*Clean Architecture*), Neal Ford, Rebecca Parsons, Patrick Kua & Pramod Sadalage (*Building Evolutionary Architectures*).

Plain-text consumers now have to know about a sentinel byte (`\x01`) to get clean output. The next consumer that doesn't strip it will quietly emit `\x01p…\x01` fragments. That includes any plugin that calls the public `pytest_assertrepr_compare` hook (`hookspec.py:938`) or reads `ReprEntry.lines`.

The built-in hook implementation now always returns lines wrapped in markers:

```python
    highlighter = deferred_highlighter   # ← public hook result now carries \x01p…\x01 spans
```

The diff already has to teach separate modules to strip them: `junitxml.py:66` (`text = strip_deferred_highlight(str(arg))` inside the generic `bin_xml_escape`), `truncate.py:147` (`_visible_len`, used at four call sites), `rewrite.py:508` and `rewrite.py:517`, and `code.py:1499` (`ReprEntry.__str__`).

The markers also end up in `ReprEntry.lines` (via `code.py:1042`). That field is serialized as-is by `reports.py:551`:

```python
        data = dataclasses.asdict(entry)   # ← ReprEntry.lines, markers included, leaves the process
```

> 🧭 **Alternative:** Keep the marker format private to the assertion package and resolve it in one place.
> - Leave `ReprEntry.lines` plain, and put the marked-up failure text in a separate private field that only `_write_entry_lines` reads.
> - Then `ReprEntry.__str__`, report serialization and `bin_xml_escape` need no marker knowledge, and the `junitxml.py` import and strip can be reverted.
> - The public `pytest_assertrepr_compare` result should stay plain text. Hand the marked variant to `callbinrepr` (same package) through a private path, not through the public hook's return value.
>
> What must keep working: colored diffs on a markup terminal, and plain JUnit/`str(exc)` output that keeps escape sequences belonging to the values under test.

---

### 🟠 2 · The exception now holds its message twice, and the generic traceback formatter matches the two copies by substring search

`src/_pytest/_code/code.py:1037` · *Principle:* **Give every fact one authoritative home** — Martin Fowler (*Refactoring*), Martin Kleppmann & Chris Riccomini (*Designing Data-Intensive Applications*).

The traceback core in `_code` now depends on a private attribute name from one plugin. It also has to keep two independently stored copies of the same explanation in agreement. Nothing re-derives one copy from the other, and nothing detects when they stop matching.

`src/_pytest/assertion/rewrite.py:517` writes the copy:

```python
    plain = strip_deferred_highlight(msg)
    err = AssertionError(plain)                 # ← copy 1: public args
    if msg != plain:
        setattr(err, DEFERRED_HL_ATTR, msg)     # ← copy 2: ad-hoc attribute on the exception
```

`src/_pytest/_code/code.py:1035` matches them by substring search:

```python
        from _pytest.assertion.highlight import DEFERRED_HL_ATTR   # ← core formatter imports the assertion plugin
        tagged = getattr(excinfo.value, DEFERRED_HL_ATTR, None)
        if isinstance(tagged, str):
            plain = str(excinfo.value)
            text = "\n".join(exlines)
            if plain and plain in text:
                exlines = text.replace(plain, tagged, 1).split("\n")   # ← matches the copies by text search
```

Before this change, `code.py` imported nothing from `_pytest.assertion`; the only mentions were comments at base lines 533 and 1043.

> 🧭 **Alternative:** Make the plain message the only stored fact.
> - Keep highlight information as data derived from that plain message (for example, lexer spans attached by the assertion package), not as a second full string.
> - Let the assertion package hand the formatter a "render failure lines" callback, or a typed field on the repr, so `_code/code.py` doesn't import `_pytest.assertion.highlight` or know `_pytest_deferred_hl` by name.
> - Combined with #1, this gives the traceback core one entry point for highlighting and removes the substring `replace`.