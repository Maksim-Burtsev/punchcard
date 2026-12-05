I found 8 issues in this diff: 5 marked important, 1 pre-existing and 2 nits. None was re-checked by running code. No CLAUDE.md applies to these files, so there are no conventions findings.

8 findings (5 🔴 Important, 1 🟣 Pre-existing, 2 🟡 Nit):

1. 🔴 Important `src/_pytest/assertion/highlight.py:158`: Raw \x01 marker bytes can show up in color terminal output. When the text holds any continuation tag, `_resolve_with_highlighter` takes the slow path, and `_highlight_group` uses `_TAG_RE.search` to resolve only the first tag on each line; later tags stay in the `suffix` unresolved. Fix: resolve the rest of each line (the suffix, and lines whose first tag starts a span) with `_resolve_line`/`_TAG_RE.sub` instead of copying them through as-is.

   Failure scenario: Run with -vv on a color terminal. Compare dicts with many equal keys, so 'Common items:' pformat output spans several lines and creates P-continuation tags, and one differing key, which gives the line `highlighter(saferepr({k: l})) + ' != ' + highlighter(saferepr({k: r}))` (_compare_mapping.py:37). That line is grouped alone, only its first tag is resolved, and the terminal prints `{'x': 1} != \x01p{'x': 2}\x01`. The same happens for `_compare_sequence.py:74` and `_compare_any.py:131`.

2. 🔴 Important `src/_pytest/_code/code.py:1440`: Traceback lines are now split differently than before, even when there are no markers. Both `_write_entry_lines` branches (here and line 1470) rebuild the lines with `"\n".join(...)` and split them with `str.splitlines()`. `splitlines()` also splits on \x0b, \x0c, \x1c-\x1e, \x85 and \u2028/\u2029, and it drops a trailing empty line. Fix: resolve each original line on its own (or split only on '\n'), and skip the join/split when nothing contains markers.

   Failure scenario: An exception message containing '\u2028' or '\x0c' (for example `assert s == 'a\x0cb'`, or a raised message with a form feed). The failure line 'E   ...a\x0cb' is split into two lines, and the second one has no 'E   ' prefix and gets wrong red/bold handling. With --tb=value-style entries, a trailing empty line in self.lines is lost.

3. 🔴 Important `src/_pytest/_code/code.py:1037`: The terminal can show an out-of-date assertion message if user code changed the exception after it was raised. `get_exconly` replaces the current `str(excinfo.value)` with the saved `_pytest_deferred_hl` text without checking that the saved text still matches the current message. Fix: also save the plain message on the exception and swap only when `str(excinfo.value)` equals it.

   Failure scenario: A helper or framework catches the rewritten AssertionError and adds context, e.g. `e.args = (e.args[0] + '\nwhile checking user 42',); raise`. Now `plain` is the new text, `tagged` is the old marked-up text, and the replace drops 'while checking user 42' from the terminal report. JUnit and str() still show it.

4. 🔴 Important `src/_pytest/assertion/__init__.py:233`: Code that calls the `pytest_assertrepr_compare` hook directly, or reads `report.longrepr...reprentries[i].lines`, now gets private SOH markers in its strings. Before, it got plain text or ANSI. Markers are removed only on pytest's own paths (`_assertion_error`, `ReprEntry.__str__`, junitxml). Fix: keep markers internal, for example by stripping them in hook results seen outside `callbinrepr`. At minimum, document the marker format and give plugins a public way to strip it.

   Failure scenario: Plugins such as pytest-check/pytest-assume call `config.hook.pytest_assertrepr_compare(...)` and put the lines into their own messages. Plugins such as pytest-html print `reprentries[-1].lines`. Either way, output contains `\x01p'abc'\x01` (SOH bytes) instead of `'abc'`, including when the terminal has no color.

5. 🔴 Important `src/_pytest/junitxml.py:66`: Marker-shaped text that users wrote themselves is silently removed. `bin_xml_escape` strips markers from every JUnit string, including captured stdout/stderr, properties and skip reasons. `_assertion_error` (rewrite.py:518) also strips them from the user's own `assert x, msg` text. Before, a literal \x01 came out as '#x01'. Fix: strip only text pytest itself produced (the explanation), not arbitrary user payloads.

   Failure scenario: A test prints the bytes '\x01pdata\x01' (for example a binary protocol dump), or uses `assert ok, '\x01Pfoo\x01'`. The JUnit system-out and the AssertionError message show 'data'/'foo' with the control bytes removed, which corrupts the recorded output.

6. 🟣 Pre-existing `src/_pytest/_code/code.py:1496`: The JUnit XML failure body still contains Pygments ANSI codes when PY_COLORS=1 or FORCE_COLOR is set, which is common in CI. junitxml builds the body with `str(report.longrepr)`, which goes through `TerminalRepr.__str__` and a StringIO TerminalWriter. `should_do_markup` returns True under those variables, so `resolve_highlight_for_writer` applies highlighting. Fix: have the `__str__` path (or junitxml) strip markers instead of resolving them, e.g. use a writer with hasmarkup=False or code_highlight=False.

   Failure scenario: `FORCE_COLOR=1 pytest -vv --junitxml=out.xml` with a failing list comparison. The <failure> body still contains '#x1B[94m...' fragments, so issue #12365 stays unfixed in CI. Only the `message` attribute comes out clean.

7. 🟡 Nit `src/_pytest/assertion/truncate.py:164`: The last line kept by truncation loses all its highlighting, and so do the continuation lines after it. `_truncate_by_char_count` replaces `final_line` with its stripped visible text. If that line started a multi-line span, the continuation chain is also broken. Fix: cut inside the tag body and keep the markers, or accept the loss and document it.

   Failure scenario: A long diff truncated by character count on a color terminal: the last shown line ('...') is plain while the lines above are colored.

8. 🟡 Nit `src/_pytest/assertion/rewrite.py:912`: Rewritten asserts no longer look up `AssertionError` by name in the test module. They now always build the builtin type through `@pytest_ar._assertion_error` (here and line 960). Fix: if the old behavior matters, pass the looked-up `AssertionError` name to the helper; otherwise note the change.

   Failure scenario: A module that rebinds `AssertionError` (e.g. `AssertionError = MyAssertionError` for custom reporting) used to get its subclass raised by failing asserts. It now gets the builtin AssertionError, so `except MyAssertionError` handlers stop matching.