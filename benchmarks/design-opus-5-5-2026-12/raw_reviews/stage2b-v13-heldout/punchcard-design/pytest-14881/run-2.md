I've run all five lenses and checked the constitution chapters. Here is the review.

## 🔴 Wrong shape. Talk before more code.

The fix is correct to keep the colors out of the assertion message. But to defer the coloring, it invents a control-character marker format that leaks into pytest's general traceback code, its serialized reports and its XML escaper, so every place that reads plain text now has to know about it and strip it. Agree on where the highlight data should live before changing more code.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 WRONG SHAPE | The marker format leaks into the general traceback code and the serialized `ReprEntry.lines` | `src/_pytest/_code/code.py:1037` |
| 2 | 🟠 RESHAPE | A second copy of the assertion message on `AssertionError`, matched back up by substring search | `src/_pytest/assertion/rewrite.py:520` |
| 3 | 🟠 RESHAPE | The general XML escaper strips the marker pattern from every value it escapes | `src/_pytest/junitxml.py:66` |

---

### 🔴 1 · The marker format leaks into the general traceback code and the serialized `ReprEntry.lines`

`src/_pytest/_code/code.py:1037` · `_pytest/_code` is the lower, general traceback layer, and it now reads a private attribute that the assertion plugin sets. It also stores `\x01`-delimited markers in the public `ReprEntry.lines` field, so xdist, report-log and any plugin that reads report entries now get the private format.

*Principle:* **Point dependencies from volatile detail toward stable policy, and count observable behavior as part of the contract.** Robert C. Martin (*Clean Architecture*), Titus Winters, Tom Manshreck & Hyrum Wright (*Software Engineering at Google*).

<details>
<summary>Evidence</summary>

At the base commit, `code.py` had no imports from `_pytest.assertion`, and `src/_pytest/assertion/util.py:12` imports `_pytest._code`. The diff adds four imports in the other direction, all inside functions, which closes the cycle. `src/_pytest/_code/code.py:1033-1042`:

```python
from _pytest.assertion.highlight import DEFERRED_HL_ATTR      # ← lower layer imports the assertion plugin
tagged = getattr(excinfo.value, DEFERRED_HL_ATTR, None)       # ← reads a private attribute set by rewrite
...
        exlines = text.replace(plain, tagged, 1).split("\n")  # ← markers go into ReprEntry.lines
```

`src/_pytest/reports.py:551` serializes `ReprEntry.lines` with `dataclasses.asdict(entry)`, so the markers end up in the JSON report format. Code that knows the format is now spread across 5 modules: `code.py` at 1037, 1437 (`_write_entry_lines`, value style), 1466 (the same method, failure lines) and 1496 (`__str__`), plus `rewrite.py` in two places, `truncate.py` in three (`_visible_len`) and `junitxml.py:66`.

</details>

> 🧭 **Alternative:** Keep `ReprEntry.lines` plain text. Carry the highlight spans out-of-band, as a list of (offset, length, lexer) entries in an optional field next to `lines`. Put the span type in `_pytest/_io` beside `TerminalWriter._highlight` so `_code` depends only on `_io`. The color terminal applies the spans, and every other consumer reads the plain lines unchanged.

---

### 🟠 2 · A second copy of the assertion message on `AssertionError`, matched back up by substring search

`src/_pytest/assertion/rewrite.py:520` · Each failing assertion now stores two full copies of its message, the plain `str(exc)` and a marked-up copy. The formatter has no shared key to link them, so it finds the plain text inside `exconly()` output and swaps the marked copy in. Any change to how `exconly` frames the message breaks that link without an error.

*Principle:* **Give every fact one authoritative home and make every other copy openly derived.** Martin Kleppmann & Chris Riccomini (*Designing Data-Intensive Applications*), Martin Fowler (*Refactoring*).

<details>
<summary>Evidence</summary>

`src/_pytest/assertion/rewrite.py:517-520` builds both copies:

```python
plain = strip_deferred_highlight(msg)
err = AssertionError(plain)
if msg != plain:
    setattr(err, DEFERRED_HL_ATTR, msg)   # ← second full copy of the message
```

`src/_pytest/_code/code.py:1040-1042` links them back by substring:

```python
if plain and plain in text:
    exlines = text.replace(plain, tagged, 1).split("\n")   # ← text search is the only link
```

The plain message and the marked copy are written separately, and the only thing tying them together is a text search.

</details>

> 🧭 **Alternative:** Store only the span annotations on the exception, using the out-of-band type from card 1 with offsets into `str(exc)`. The plain message then stays the single source, the spans are derived from it, and the `replace` step goes away.

---

### 🟠 3 · The general XML escaper strips the marker pattern from every value it escapes

`src/_pytest/junitxml.py:66` · `bin_xml_escape` also escapes captured stdout/stderr (`:193`), properties (`:108`) and skip reasons (`:242`, `:253`). It now quietly rewrites any value that matches the marker pattern. This is the same mistake the description criticizes in #14605: a general output layer deleting characters that belong to user content.

*Principle:* **Weaken the kind of agreement two parts share as the distance between them grows.** Mark Richards & Neal Ford (*Fundamentals of Software Architecture*), Robert C. Martin (*Clean Architecture*).

<details>
<summary>Evidence</summary>

`src/_pytest/junitxml.py:65-67`:

```python
# Drop pytest highlight markers before escaping so they cannot leak as #x01.
text = strip_deferred_highlight(str(arg))   # ← runs on every escaped value, not just failures
return re.sub(illegal_xml_re, repl, text)
```

The failure text already arrives without markers by other routes: `reprcrash.message` comes from the plain `AssertionError` (`rewrite.py:518`), and `str(report.longrepr)` strips through `resolve_highlight_for_writer`, which `ReprEntry._write_entry_lines` calls when rendering to a plain-text writer. So this line is a second line of defense, and it is placed in the one function that processes all user-supplied text.

</details>

> 🧭 **Alternative:** Delete the strip from `bin_xml_escape`. If a guard is still wanted after card 1, apply it only to the failure message in `append_failure`, so captured output and properties pass through untouched.