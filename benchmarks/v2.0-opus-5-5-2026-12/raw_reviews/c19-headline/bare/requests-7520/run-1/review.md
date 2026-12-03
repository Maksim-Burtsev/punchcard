I found two regressions in this range, both introduced by the new quote-aware splitting, plus one note about the description. The headline fix itself, `split("=", 1)`, is correct. I checked the cases below by running copies of the new functions on their own; I didn't run the project's tests.

1. **A `"` inside the `<URL>` breaks the parse** (`src/requests/utils.py:994`). The new splitter starts or ends a quoted section at every `"`, including ones inside the URL in angle brackets. After that, the rest of the header is treated as part of one link.
   - Input: `<http://x/a"b>; rel="next", <http://y>; rel="prev"`
   - Now: `[{'url': 'http://x/a"b', 'rel': 'prev'}]`. The second link is gone and the first one has the wrong `rel`.
   - Before this change, it returned both links correctly.

2. **One stray quote in an unquoted value swallows the rest of the header** (`src/requests/utils.py:975`). Both new splitters assume quotes always come in pairs, so a single `"` hides every `;` and `, <` after it.
   - Input: `<http://x>; title=a"b; rel=next, <http://y>; rel=prev`
   - Now: `title` absorbs everything after it, so the first link loses its `rel` and the second link is lost.
   - The old code handled this, and real servers do send malformed Link headers.

   **Suggested fix for both:** only treat `"` as the start of a quoted value when it comes right after `=`, and ignore quotes inside `<...>`.

3. **The description only covers the one-line fix** (nit). It describes the `maxsplit` change alone. The two later commits add new splitting functions and change behavior, and the description and test notes don't mention them.
