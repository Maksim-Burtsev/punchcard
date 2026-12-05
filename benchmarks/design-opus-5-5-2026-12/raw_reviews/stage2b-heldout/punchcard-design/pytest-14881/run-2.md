## 🔴 Wrong shape. Talk before more code.

Hand this to a human before writing more code. Moving Pygments to display time is the right idea, but the PR does it with a private `\x01` byte protocol carried inside ordinary strings. The plugin's public hook result, `ReprEntry.lines` (which xdist serializes), the truncator, the JUnit XML escaper and the traceback formatter all now have to know about that protocol. On top of that, a second copy of the assertion message is stored on the exception and matched back in by substring search.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 WRONG SHAPE | Private `\x01` marker protocol leaks through generic layers and published surfaces | `src/_pytest/junitxml.py:66` |
| 2 | 🟠 RESHAPE | Shadow copy of the assertion message on the exception, matched back by substring replace | `src/_pytest/_code/code.py:1035` |

---

### 🔴 1 · Private `\x01` marker protocol leaks through generic layers and published surfaces

`src/_pytest/junitxml.py:66` · *Principle:* **Weaken the agreement as distance grows; keep dependencies pointing toward stable policy**: Robert C. Martin (*Clean Architecture*), Mark Richards & Neal Ford (*Fundamentals of Software Architecture*).

The markers have a meaning that only `_pytest.assertion.highlight` defines, but they now travel in plain `str` values across module and process boundaries. Every plain-text consumer has to remember to strip them. Any consumer that forgets will see raw SOH bytes, and nothing in the type system tells it so.

The diff already needs separate strip sites in:
- `rewrite._call_assertion_pass` (`rewrite.py:508`)
- `_assertion_error` (`rewrite.py:517`)
- four length and slice sites in `truncate.py` (`:50`, `:121`, `:131`, `:145–164`)
- `ReprEntry.__str__` (`code.py:1496`)
- `bin_xml_escape`
- the `callop` test helper

That count of sites is a sign the encoding is in the wrong place. The generic XML escaper, which is also used for properties, attributes and skip reasons, now imports an assertion-plugin detail:

```python
from _pytest.assertion.highlight import strip_deferred_highlight   # junitxml.py:25 ← generic reporter → assertion plugin
...
    # Drop pytest highlight markers before escaping so they cannot leak as #x01.
    text = strip_deferred_highlight(str(arg))                       # junitxml.py:66
```

`src/_pytest/_code/code.py` imports nothing from `_pytest.assertion` at the base commit (its import list at lines 36–47 is `_code`, `_io`, `compat`, `deprecated`, `pathlib`). It now reaches into `_pytest.assertion.highlight` at lines 1035, 1437, 1466 and 1496.

The markers also end up in data that leaves pytest. `ReprEntry.lines` is produced by `get_exconly` (`code.py:983`), serialized with `dataclasses.asdict` (`reports.py:551`) and rebuilt from `data["lines"]` (`reports.py:636`). The built-in `pytest_assertrepr_compare` result, a hook documented in `hookspec.py:938` as returning "a list of strings", now returns marker-wrapped strings (`assertion/__init__.py:233`).

> 🧭 **Alternative:** Keep the highlight information out of band so that every string crossing a boundary stays plain. Comparison helpers would return plain text plus structured spans (offset, length, lexer). The rewrite helper would attach those spans to the exception. `ReprEntry` would gain one optional structured field, filled only by `FormattedExcinfo`, and only `ReprEntry._write_entry_lines` would read it when `tw.hasmarkup`. Then the strip calls in `junitxml.py`, `truncate.py`, `ReprEntry.__str__`, `_call_assertion_pass` and the `callop` test helper can all be deleted. `bin_xml_escape` would go back to knowing nothing about assertions. The fix must still keep user-supplied escape sequences unchanged in `str(exc)` and in the XML.

---

### 🟠 2 · Shadow copy of the assertion message on the exception, matched back by substring replace

`src/_pytest/_code/code.py:1035` · *Principle:* **Give every fact one authoritative home**: Steve McConnell (*Code Complete*), Martin Fowler (*Refactoring*).

The assertion message now lives in two places. `str(exc)` holds the plain text, and a private `_pytest_deferred_hl` attribute holds a marked-up copy. Nothing re-derives the copy or keeps it in sync. Instead, the generic exception formatter splices the copy back in with a textual search over `exconly()` output.

That reconciliation rule is now owned by `_code`, a layer that should not have to know assertion internals. Any future change to how `exconly` decorates the message, or to how the exception's text is produced, makes the two copies disagree, and the code then silently falls back to plain output.

`src/_pytest/assertion/rewrite.py:517` writes the copy:

```python
    plain = strip_deferred_highlight(msg)
    err = AssertionError(plain)
    if msg != plain:
        setattr(err, DEFERRED_HL_ATTR, msg)        # ← second home for the same message
```

`src/_pytest/_code/code.py:1035` reads it back:

```python
        tagged = getattr(excinfo.value, DEFERRED_HL_ATTR, None)
        if isinstance(tagged, str):
            plain = str(excinfo.value)
            text = "\n".join(exlines)
            if plain and plain in text:
                exlines = text.replace(plain, tagged, 1).split("\n")   # ← sync by substring search
```

> 🧭 **Alternative:** Keep the message text in one place, `str(exc)`, and attach only derived data that points into it (the span list from card 1). That way nothing has to be matched back by search: the formatter applies spans to the text it already has, at the single `toterminal` site. If the spans no longer fit the text, the formatter should detect that directly from the span offsets rather than through a substring miss.