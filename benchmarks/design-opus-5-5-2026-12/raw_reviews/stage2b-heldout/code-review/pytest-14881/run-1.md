8 findings (7 🔴 Important, 1 🟡 Nit):

1. 🔴 Important `src/_pytest/assertion/highlight.py:170`: Raw `\x01p...\x01` markers can show up in colored terminal output. When an explanation contains any multi-line span, `_resolve_with_highlighter` takes the slow path, and `_highlight_group` resolves only the first tag on each line. Every later tag on that line is copied into `suffix` without being resolved. Fix: run `_resolve_line` on each line's prefix and suffix (or resolve the leftover tags after grouping).

   Failure scenario: Run `assert {'a': 1, 'b': 1, 'c': 2} == {'a': 2, 'b': 1, 'c': 2}` with `--color=yes -vv`. The 'Common items' pformat block is multi-line, which triggers the slow path. The line `{'a': 1} != {'a': 2}` is then printed as `<hl{'a': 1}> != \x01p{'a': 2}\x01`. I reproduced this with the module directly: the output was `"<{'a': 1}> != \x01p{'a': 2}\x01"`. The same thing happens to any 'X != Y' or 'At index' line that shares an explanation with a multi-line text or pformat diff.

2. 🔴 Important `src/_pytest/assertion/highlight.py:171`: Highlighted lines can be shifted onto the wrong rows. `_highlight_group` pairs the output of `highlighter("\n".join(bodies))` with the original lines by index. Pygments strips leading and trailing newlines by default (`stripnl=True`), so empty bodies at either end change the line count. Fix: don't rely on the highlighter keeping line counts. Either highlight each line separately, or check that `len(hl_lines) == len(lines)` and fall back to per-line highlighting when it doesn't.

   Failure scenario: A python-lexer span whose source starts with blank lines (for example `deferred_highlighter('\n\nfoo\nbar')`) resolves to `'foo\nbar\n\n'` instead of `'\n\nfoo\nbar'`. Each prefix (for example `E   `) is then attached to the wrong content, and the order of the lines changes.

3. 🔴 Important `src/_pytest/assertion/rewrite.py:517`: User-supplied assertion messages are now changed silently. `_assertion_error` strips the markers from the entire formatted message, including the user's `assert x, msg` text, and `strip_deferred_highlight` removes any `\x01[pdPD]...\x01` sequence wherever it appears. Fix: mark only the spans pytest generated (for example, escape SOH in the user message and in non-highlighted text before it is concatenated), or use a marker that cannot occur in user text.

   Failure scenario: `assert False, '\x01pfoo\x01'` now raises `AssertionError('foo\nassert False')` rather than the message the user wrote, so `pytest.raises(match=...)` and `str(exc)` see different text. When markers are present, `get_exconly` also swaps in the tagged text, which can pair the user's raw SOH bytes with unrelated tags.

4. 🔴 Important `src/_pytest/junitxml.py:66`: `bin_xml_escape` is used for every value written to the XML, including captured stdout/stderr, logs and properties. It now strips anything that looks like a pytest marker from all of them, so user data containing SOH sequences changes silently instead of being escaped as `#x01`. Fix: strip markers only from the failure message and longrepr text that pytest built, not inside the generic escaper.

   Failure scenario: A test prints `'\x01Pdata\x01'` to stdout. Before this change, system-out contained `#x01Pdata#x01`. Now it contains `data`, which loses and misreports the test's real output.

5. 🔴 Important `src/_pytest/_code/code.py:1042`: Markers now leak into the serialized reports that plugins consume. `get_exconly` puts the tagged text into `ReprEntry.lines`, and only `__str__` and `toterminal` strip it. `_report_to_json` (used by xdist, pytest-reportlog and similar plugins) serializes `reprentry.lines` with the `\x01` markers still in them. Fix: keep the plain lines in `ReprEntry.lines` and store the tagged version separately, or strip markers during serialization.

   Failure scenario: Run `pytest -vv --report-log=log.json` with a failing list comparison. The `longrepr.reprtraceback.reprentries[].data.lines` entries in the JSON contain `\x01p1\x01`-style markers. The same happens for any plugin that reads `entry.lines` (for example HTML reporters).

6. 🔴 Important `src/_pytest/assertion/__init__.py:233`: The public `pytest_assertrepr_compare` hook now returns strings with private SOH markers in them. Plugins that call the hook or wrap it with a hookwrapper, and code that inspects the explanation, get `\x01p...\x01` noise. The test helper `callop` had to strip these markers itself, which shows the API change. Fix: keep the hook result plain, or document the change and provide a public way to strip the markers.

   Failure scenario: A plugin hookwrapper post-processes `outcome.get_result()` (for example to add notes or match lines) and gets lines like `'At index 0 diff: \x01p1\x01 != \x01p3\x01'`.

7. 🔴 Important `src/_pytest/_code/code.py:1470`: When markers are present, failure lines are rejoined with `\n` and split again with `str.splitlines()`. That splits on other line-boundary characters too (`\x0b`, `\x0c`, `\x1c`-`\x1e`, `\x85`, `\u2028`), and it drops a trailing empty line. As a result, terminal output differs from the original lines. The same problem exists in the `style == 'value'` branch (line 1439). Fix: resolve each line on its own, or use `split('\n')` (and handle the `\n` that `_highlight_group` appends) so the original line structure is kept.

   Failure scenario: `assert [1] == [2], 'a\u2028b'` with `--color=yes -vv` prints the custom message split across two `E` lines. A `value`-style entry whose last line is empty loses that line.

8. 🟡 Nit `src/_pytest/assertion/rewrite.py:912`: Rewritten asserts now always raise the builtin `AssertionError` through `@pytest_ar._assertion_error`. Before, the code used `ast.Name('AssertionError')`, which was looked up in the test module's own namespace. Modules that shadow or replace `AssertionError` (for example to subclass it) no longer get their own class. Fix: if this change is intended, document it. Otherwise pass the class looked up in the module (`ast.Name('AssertionError')`) to the helper.

   Failure scenario: A test module defines `class AssertionError(builtins.AssertionError): ...` and catches it in a fixture or hook. After the change, rewritten asserts raise the builtin class instead, so the module's handling no longer matches.