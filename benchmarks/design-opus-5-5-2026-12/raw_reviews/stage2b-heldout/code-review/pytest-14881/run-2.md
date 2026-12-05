No CLAUDE.md files govern this repository, so there were no convention findings. I reproduced the first finding by running `highlight.py` by itself. The others come from reading the code.

8 findings (7 🔴 Important, 1 🟡 Nit):

1. 🔴 Important `src/_pytest/assertion/highlight.py:153`: On a color terminal, raw `\x01p...\x01` markers can show up in the output instead of colored text. In the multi-line path, `_highlight_group` only resolves the first marker on each line, and any later marker on that line is copied unchanged into `suffix`. Fix: run `_resolve_line()` on each line's suffix (and on any text that isn't the grouped span) before rendering it.

   Failure scenario: `assert {'a': [long list...], 'c': 1} == {'a': [same], 'c': 2}` with `-vv --color=yes`. The 'Common items' pformat spans several lines, so the text contains `\x01P` and takes the slow path. The line `{'c': 1} != {'c': 2}` holds two markers and prints as `<hl {'c': 1}> != \x01p{'c': 2}\x01`, so a stray 'p' and SOH bytes reach the terminal. Reproduced: `resolve_highlight` returned `"...<p:{'c': 1}> != \x01p{'c': 2}\x01"`.

2. 🔴 Important `src/_pytest/_code/code.py:1469`: Every failure's `E` lines are now joined and then split with `str.splitlines()`. That also splits on `\r`, `\x0b`, `\x0c`, `\x1c`-`\x1e`, `\x85`, `\u2028` and `\u2029`, and it drops a trailing empty element. Before, each line was written as-is. This runs even when the text has no highlight markers, because `resolve_highlight_for_writer` returns the text unchanged and it is split anyway. The style=='value' branch at line 1440 and the slow path's `text.splitlines(keepends=True)` in highlight.py do the same. Fix: split on '\n' only (`resolved.split('\n')`), and skip the join/split entirely when there are no markers.

   Failure scenario: `raise ValueError('progress\rdone')` or a message containing `\u2028`/`\x0c`: the single `E   ...` red line becomes two lines, the second without the `E` indent. A trailing '' entry in `self.lines` (value style) is silently dropped.

3. 🔴 Important `src/_pytest/junitxml.py:66`: JUnit XML now silently changes user data that happens to look like a pytest marker. `bin_xml_escape` is used for every value in the report (captured stdout/stderr, properties, skip reasons, test names), and it now runs `strip_deferred_highlight` on all of them. Fix: strip markers only where the assertion longrepr/message is produced (or rely on the existing `str()` stripping) and leave `bin_xml_escape` generic.

   Failure scenario: A test prints binary or protocol output such as `print('\x01dSTATUS\x01')`. Before, the XML showed `#x01dSTATUS#x01`. Now system-out shows just `STATUS`, and the bytes the user produced are lost.

4. 🔴 Important `src/_pytest/assertion/rewrite.py:517`: User content that looks like a marker gets rewritten in the public `AssertionError` message. `_assertion_error` calls `strip_deferred_highlight` on the whole formatted message, which includes the user's assert message and unhighlighted explanation text (e.g. `_notin_text`, which uses `dummy_highlighter` on raw strings), and that text is never escaped. This contradicts the PR's goal of leaving user-provided content alone. Fix: escape SOH in user/unhighlighted parts (e.g. in `_format_assertmsg` / `callbinrepr`), or use a marker sequence that can't occur in user text.

   Failure scenario: `assert False, 'got \x01pX\x01'` produces `str(exc) == 'got X'`. Likewise `assert '\x01dA\x01' not in s` loses the bytes from the explanation, and `pytest.raises(match=...)` on the raw bytes no longer matches.

5. 🔴 Important `src/_pytest/_code/code.py:1042`: If an AssertionError is changed after it is raised, the terminal shows the old message. `get_exconly` replaces the current `str(exc)` with the stashed `_pytest_deferred_hl` text without checking that the stash still matches the current message. Fix: store the plain text next to the tagged text and swap only when `str(excinfo.value)` equals the stored plain text.

   Failure scenario: A helper catches the error and adds context: `except AssertionError as e: e.args = (f'{e}\ncontext: user=42',); raise`. The new plain text contains the old one, so `plain in text` is true and the entire current message is replaced by the stale tagged explanation. The terminal drops 'context: user=42', while JUnit and `str()` still show it.

6. 🔴 Important `src/_pytest/assertion/__init__.py:233`: Plugins and other tools that read the explanation now always get private `\x01` markers. That covers `ReprEntry.lines`, the serialized reports from `_to_json` (used by xdist and report-log), and direct callers of the `pytest_assertrepr_compare` hook. This happens even with `--color=no` or `--code-highlight=no`, where they used to get plain text. Only `__str__`, the terminal writer and junitxml strip the markers. Fix: strip markers when serializing reports and in other public-facing outputs, or keep `reprentry.lines` plain and store the tagged text separately.

   Failure scenario: `pytest -vv --color=no --report-log=log.json` with a failing list comparison: the longrepr lines in log.json contain `\x01p[1, 2, 3]\x01`. Before, they had plain text. pytest-html and similar plugins that render `reprentry.lines` show garbage characters.

7. 🔴 Important `src/_pytest/assertion/highlight.py:172`: Multi-line highlighted blocks can come out misaligned. `_highlight_group` assumes Pygments returns exactly one output line per input body line. But Pygments lexers default to `stripnl=True` and drop leading and trailing blank lines, so an empty body at either end shifts every following highlighted line onto the wrong prefix. Fix: create the lexers with `stripnl=False`, or check that the line counts match and fall back to per-line resolution when they don't.

   Failure scenario: A highlighted source that starts or ends with an empty line, e.g. `deferred_highlighter('\nfoo\nbar')`, comes back from Pygments with one line fewer. The `E` prefixes then get paired with the wrong content and the last line is blank.

8. 🟡 Nit `src/_pytest/assertion/truncate.py:165`: When an explanation is cut by character count, the last kept line loses its color, and if it was the start of a multi-line span its continuation is broken off. `_truncate_by_char_count` strips the markers from the final line before slicing it. Fix: slice the source inside the marker and re-wrap it, or accept the plain line and document that the last line is uncolored.

   Failure scenario: `-v` with a long list diff that hits the 640-char limit mid-line: the final visible diff line before '...Full output truncated' is printed without syntax colors.