Context read; I'm writing up the review now.

## 🟠 Reshape #1…#2 before merge.

Moving the colouring to display time is the right idea. But the change puts the "highlight this span" information inside the text itself, using hidden marker characters. Every module that handles plain text now has to know about those markers. Keep the marker format in one place before merging.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Hidden marker format spreads across five modules and makes `_code` import from `assertion` | `src/_pytest/_code/code.py:1035` |
| 2 | 🟠 RESHAPE | The general XML escaper now deletes pytest markers from every value it writes | `src/_pytest/junitxml.py:66` |

---

### 🟠 1 · Hidden marker format spreads across five modules and makes `_code` import from `assertion`

`src/_pytest/_code/code.py:1035` · Every module that handles explanation text now has to know the `\x01…\x01` marker format, and nothing checks that a module strips it. Any plain-text consumer added later will leak the markers by default.

*Principle:* **Weaken the kind of agreement two parts share as the distance between them grows** — Robert C. Martin (*Clean Architecture*), Mark Richards & Neal Ford (*Fundamentals of Software Architecture*).

<details>
<summary>Evidence</summary>

The marker format is defined in `src/_pytest/assertion/highlight.py`. Five other places must handle it by hand: `rewrite.py:508` and `rewrite.py:517`, `truncate.py:147` and `truncate.py:164`, `junitxml.py:66`, and four local imports in `_code/code.py`. In `_code/code.py:1035` the low-level traceback formatter reaches into the assertion plugin. It reads a private attribute and puts the marked text back in by searching for the plain message inside the `exconly()` output:

```python
from _pytest.assertion.highlight import DEFERRED_HL_ATTR     # ← _code → assertion
tagged = getattr(excinfo.value, DEFERRED_HL_ATTR, None)
if isinstance(tagged, str):
    plain = str(excinfo.value)
    text = "\n".join(exlines)
    if plain and plain in text:
        exlines = text.replace(plain, tagged, 1).split("\n")  # ← finds its place by text search
```

The same pattern repeats at `code.py:1437`, `code.py:1466` and `code.py:1496`. `src/_pytest/assertion/util.py:12` already has `import _pytest._code`, so the two packages now import each other. The imports are placed inside functions so that the cycle doesn't break at import time.

</details>

> 🧭 **Alternative:** Keep the marker format next to `TerminalWriter._highlight` (`src/_pytest/_io/terminalwriter.py:235`), which `_code` already imports. Better still, carry the highlight spans as structured data on the repr entry instead of inside the strings. Then truncation, the `pytest_assertion_pass` hook, `__str__` and JUnit XML never see markers, and terminal output keeps its Pygments colours.

---

### 🟠 2 · The general XML escaper now deletes pytest markers from every value it writes

`src/_pytest/junitxml.py:66` · `bin_xml_escape` runs on captured stdout and stderr, logs, properties, test names and skip reasons. Each of these now goes through the assertion plugin's marker stripping, so user text that happens to match the marker pattern is removed instead of being shown as `#x01`. That is the same kind of error the description gives for rejecting #14605.

*Principle:* **Fix the fault, not the symptom** — Steve McConnell (*Code Complete*), Mark Seemann (*Code That Fits in Your Head*).

<details>
<summary>Evidence</summary>

At `src/_pytest/junitxml.py:65-67`:

```python
# Drop pytest highlight markers before escaping so they cannot leak as #x01.
text = strip_deferred_highlight(str(arg))   # ← applied to every XML value
return re.sub(illegal_xml_re, repl, text)
```

The function's docstring promises only to escape characters that are invalid in XML. It is called for captured output (`junitxml.py:193`), properties (`:108`, `:703`), attributes (`:111`), the testcase name (`:130`) and skip details (`:255`). The PR already makes the `AssertionError` message plain (`rewrite.py:517`) and strips markers in `ReprEntry.__str__` (`code.py:1496`). So this third strip is a defensive guard at a point where the symptom appears, not at the place that produces the markers.

</details>

> 🧭 **Alternative:** Remove the strip from `bin_xml_escape` and let the code that produces the explanation (card 1) hand plain text to every consumer that isn't a terminal. That keeps the escaper doing one job: making text valid XML.