## 🟠 Reshape #1–#2 before merge.

Moving Pygments out of comparison time and into display time is the right idea. The problem is how the colour information travels: it is hidden as control characters inside strings that many other parts of pytest also read. Make that information explicit and keep it inside the assertion layer before handing the change to `/punchcard`.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Private SOH marker protocol rides in-band through shared text fields | `src/_pytest/_code/code.py:1496` |
| 2 | 🟠 RESHAPE | Generic traceback layer reaches into assertion internals and splices strings | `src/_pytest/_code/code.py:1035` |
| 3 | 🟡 DESIGN NOTE | Highlight gating re-implemented by duck-typing the writer | `src/_pytest/assertion/highlight.py:193` |

---

### 🟠 1 · Private SOH marker protocol rides in-band through shared text fields

`src/_pytest/_code/code.py:1496` · `ReprEntry.lines` (a public field) now carries a private marker format, so every plain-text consumer must remember to strip it. That rule is already copied by hand into six places in four modules, and `ReprEntry.lines` is serialized for xdist with the markers inside.

*Principle:* **Treat duplicated knowledge as a defect on sight** — John Ousterhout (*A Philosophy of Software Design*), Martin Fowler (*Refactoring*).

<details>
<summary>Evidence</summary>

The marker format is a new encoding inside ordinary strings (`src/_pytest/assertion/highlight.py:21-25`). Each consumer that needs plain text has to undo it on its own:

```python
# src/_pytest/_code/code.py:1496-1499
from _pytest.assertion.highlight import strip_deferred_highlight
"\n".join(strip_deferred_highlight(line) for line in self.lines),   # ← copy 1
# src/_pytest/junitxml.py:66
text = strip_deferred_highlight(str(arg))                          # ← copy 2, in a generic XML escaper
# src/_pytest/assertion/truncate.py:147, 164
return len(strip_deferred_highlight(line))                         # ← copies 3–4: length math must skip markers
# src/_pytest/assertion/rewrite.py:508, 517
util._assertion_pass(lineno, orig, strip_deferred_highlight(expl)) # ← copies 5–6
```

`src/_pytest/reports.py:550` serializes entries with `dataclasses.asdict(entry)`, and `reports.py:636` rebuilds them from `data["lines"]`. So the private encoding becomes part of the report wire format. Every reader of `lines` or `longrepr`, inside or outside this repo, now has an unwritten duty to strip markers. The truncation changes show the cost spreading: code that only counts characters had to learn the encoding too.

</details>

> 🧭 **Alternative:** Keep `ReprEntry.lines`, `str(exc)`, and serialized reports plain. Carry the tagged explanation in a separate optional field (for example `ReprEntry.highlighted_lines`) that only `_write_entry_lines` reads. Then the stripping in `junitxml.bin_xml_escape`, `ReprEntry.__str__`, and `truncate.py` can be deleted.

---

### 🟠 2 · Generic traceback layer reaches into assertion internals and splices strings

`src/_pytest/_code/code.py:1035` · `ExceptionInfoFormatter` is the general traceback formatter, used for every exception type. It now knows one plugin's private exception attribute and repairs `exconly()` output by text substitution. Any change to how the assertion plugin builds its message now has to stay in step with this splice in `_code`.

*Principle:* **Point every new dependency edge from volatile detail toward stable policy** — Robert C. Martin (*Clean Architecture*), Diomidis Spinellis (*Code Reading*).

<details>
<summary>Evidence</summary>

Before this change, `_code/code.py` imported nothing from `_pytest.assertion` (lines 36–47). It now has three function-local imports of it, at lines 1035, 1437 and 1466. The splice in `get_exconly`:

```python
from _pytest.assertion.highlight import DEFERRED_HL_ATTR
tagged = getattr(excinfo.value, DEFERRED_HL_ATTR, None)   # ← lower layer reads a plugin's private attr
if isinstance(tagged, str):
    plain = str(excinfo.value)
    text = "\n".join(exlines)
    if plain and plain in text:
        exlines = text.replace(plain, tagged, 1).split("\n")   # ← reconstructs by substring match
```

The match depends on how `exconly(tryshort=True)` happens to frame `str(exc)`, which is an implicit agreement between two modules. The exception is created in `rewrite.py:_assertion_error`, and the hidden attribute only exists so this splice can recover the tagged text later.

</details>

> 🧭 **Alternative:** Give the traceback layer one neutral way to get display text from an exception (for example an optional method or field set by `_assertion_error`). Formatting the highlighted variant then stays inside `_pytest.assertion`, and `_code` never imports the assertion package or splices strings.

---

### 🟡 3 · Highlight gating re-implemented by duck-typing the writer

`src/_pytest/assertion/highlight.py:193` · `resolve_highlight_for_writer` re-checks `hasmarkup`/`code_highlight` with `getattr` defaults. `TerminalWriter._highlight` already makes the same decision (`src/_pytest/_io/terminalwriter.py:239`), so the rule for "should we colour?" now lives in two places that can drift apart.

*Principle:* **Treat duplicated knowledge as a defect on sight** — Steve McConnell (*Code Complete*), Kent Beck (*Implementation Patterns*).

<details>
<summary>Evidence</summary>

```python
# src/_pytest/assertion/highlight.py:193-196
hasmarkup = getattr(tw, "hasmarkup", False)
code_highlight = getattr(tw, "code_highlight", True)
highlight = getattr(tw, "_highlight", None)
if hasmarkup and code_highlight and highlight is not None:
# src/_pytest/_io/terminalwriter.py:239
if not source or not self.hasmarkup or not self.code_highlight:
    return source
```

The docstring says `tw` is left untyped for `TWMock`. In other words, the production signature was loosened to suit a test double.

</details>

> 🧭 **Alternative:** Type `tw` as `TerminalWriter`, call `tw._highlight` on each span, and let it decide whether to colour. Update `TWMock` to provide `_highlight` rather than loosening the production signature.