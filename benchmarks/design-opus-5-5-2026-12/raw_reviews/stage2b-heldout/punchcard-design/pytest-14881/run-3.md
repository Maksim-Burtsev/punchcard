## 🟠 Reshape #1–#2 before merge.

Before this goes to `/punchcard`, rework two things. Keep the SOH highlight markers inside the code that writes the traceback to the terminal, and move the marker format into `_pytest._io`, so the generic traceback code no longer imports assertion internals.

The PR is right that pytest's colors belong at display time, not at comparison time. The way it gets there causes the problem. It puts a private SOH marker format inside ordinary strings. Then every place that reads those strings as plain text has to know to remove the markers. This diff adds that removal by hand in five places: JUnit XML, the truncation code, the assertion-pass hook, `ReprEntry.__str__`, and the `AssertionError` constructor. Report serialization doesn't strip them.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Private SOH markers leak into `ReprEntry.lines`, and every plain-text reader must strip them | `src/_pytest/_code/code.py:1038` |
| 2 | 🟠 RESHAPE | Generic traceback code now depends on `_pytest.assertion` and probes the writer with `getattr` | `src/_pytest/assertion/highlight.py:186` |

---

### 🟠 1 · Private SOH markers leak into `ReprEntry.lines`, and every plain-text reader must strip them

`src/_pytest/_code/code.py:1038` · *Principle:* **Weaken the kind of agreement as distance grows; count observable behavior as part of the contract** — Robert C. Martin (*Clean Architecture*), Mark Richards & Neal Ford (*Fundamentals of Software Architecture*).

Five modules (rewrite, truncate, junitxml, `_code`, highlight) now depend on what `\x01p…\x01` means. Any reader that doesn't know about it gets marker bytes in its text. That includes report serialization and any plugin that reads `ReprEntry.lines`.

`get_exconly` puts the marked-up text back into the traceback lines. These lines are a public dataclass field:

```python
tagged = getattr(excinfo.value, DEFERRED_HL_ATTR, None)
if isinstance(tagged, str):
    plain = str(excinfo.value)
    text = "\n".join(exlines)
    if plain and plain in text:
        exlines = text.replace(plain, tagged, 1).split("\n")   # ← markers enter ReprEntry.lines
```

`src/_pytest/reports.py:551` serializes entries field by field, so the markers go wherever the serialized report goes:

```python
data = dataclasses.asdict(entry)   # ← lines go out with \x01 markers
```

The diff then patches readers one at a time. `src/_pytest/junitxml.py:66` is the general XML escape function used for every value, and it now has to understand assertion markers:

```python
text = strip_deferred_highlight(str(arg))   # ← generic escaper knows a private format
```

The same kind of strip call appears in `rewrite._call_assertion_pass`, `rewrite._assertion_error`, `truncate._visible_len` and `ReprEntry.__str__`. Any new plain-text reader added later will need one too. The PR's stated goal is to stop pytest's display concerns from leaking into plain-text outputs. This shape still leaks them, just in a different form.

> 🧭 **Alternative:** Keep `ReprEntry.lines`, `str(exc)` and `reprcrash` plain, which `_assertion_error` already does for the exception message. Store the marked-up explanation in a separate field that only the terminal output reads. For example, `get_exconly` could fill an optional `ReprEntry` field from `DEFERRED_HL_ATTR` instead of swapping it into `lines`. Then `ReprEntry.toterminal` would be the only place that resolves markers. You could delete the strip calls in `bin_xml_escape`, `ReprEntry.__str__` and `_call_assertion_pass`. Serialized reports and the `lines` field would keep their current meaning. Markers would stay only in the assertion code that builds the message, before `_assertion_error` and the truncation step.

---

### 🟠 2 · Generic traceback code now depends on `_pytest.assertion` and probes the writer with `getattr`

`src/_pytest/assertion/highlight.py:186` · *Principle:* **Point every new dependency edge from volatile detail toward stable policy** — Dave Thomas & Andy Hunt (*The Pragmatic Programmer*), Robert C. Martin (*Clean Architecture*).

`_pytest/_code/code.py` formats every traceback in pytest. Before this diff it had no imports from `_pytest.assertion`. Now it imports from it at four places, all inside functions, and three of them are in `ReprEntry`, the central rendering class. The import grep turns up only these four sites. The diff also adds a second check for "should we highlight", with untyped access to the writer, and that check lives in the assertion package.

`src/_pytest/assertion/highlight.py:186-198`:

```python
def resolve_highlight_for_writer(text: str, tw: object) -> str:   # ← untyped "so tests can pass TWMock"
    ...
    hasmarkup = getattr(tw, "hasmarkup", False)
    code_highlight = getattr(tw, "code_highlight", True)
    highlight = getattr(tw, "_highlight", None)                  # ← reaches a private method
    if hasmarkup and code_highlight and highlight is not None:
```

That check already exists in the class that does the highlighting. `src/_pytest/_io/terminalwriter.py:239`:

```python
if not source or not self.hasmarkup or not self.code_highlight:
    return source
```

The traceback layer now depends on a feature-specific package and on a private method of `TerminalWriter`, found by duck typing. The highlight on/off check is also defined in two places, so if one changes the other can silently stop matching.

> 🧭 **Alternative:** Move the marker format (`deferred_highlighter`, `strip_deferred_highlight`, the group-resolve logic) into `_pytest._io`, next to `TerminalWriter._highlight`, which already owns the `"python"`/`"diff"` lexers. Then add a typed `TerminalWriter` method that resolves markers and reuses `_highlight`'s own markup check. `_code/code.py` already imports `TerminalWriter` from `_pytest._io` (line 41). Both `_code` and `assertion` would then depend downward on `_io`, and the `getattr` checks would go away. The `DEFERRED_HL_ATTR` lookup moves along with Card 1's terminal-only field.