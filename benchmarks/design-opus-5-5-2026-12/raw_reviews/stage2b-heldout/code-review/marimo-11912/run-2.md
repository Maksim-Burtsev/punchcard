I found 4 issues in this change: 3 correctness bugs in the new editor tracking and 1 convention nit. All 4 come from reading the code; no verify pass ran.

- **Two real bugs:** the first two findings below. They come from the module-level `WeakSet` that, once an island is marked, makes it trust only its marked editor.
- **One older bug:** the run-button fallback reads stale code. The change didn't cause it, but the new code path relies on it.
- **One rule finding:** the rule comes from `AGENTS.md`, which the root `CLAUDE.md` pulls in with `@AGENTS.md`.

The new marker attribute shows up in the code editor plugin's parsed dataset as `islandCodeEditor: {}`. The plugin's validator is a non-strict `z.object`, so this doesn't break anything and I didn't report it.

5 findings (3 🔴 Important, 1 🟣 Pre-existing, 1 🟡 Nit):

1. 🔴 Important `frontend/src/core/islands/parse.ts:456`: Once an island is in `islandsWithTrackedCodeEditor`, `findIslandCodeEditor` only accepts an editor that has `data-island-code-editor`, and it never looks at the DOM again. If the same `<marimo-island>` element later gets new source markup (a new `<marimo-cell-output>` plus an unmarked `display_code` editor, for example after a re-hydration or innerHTML swap followed by reconnect or a source-changed event), the cell's real editor is never found. Fix: only take the marked-only path when a marked editor actually exists, otherwise fall back to the `<marimo-cell-output>` check. Or clear the WeakSet entry when the source DOM is captured again.

   Failure scenario: An island renders once (tracked, no marked editor or a different one). Its children are then replaced with fresh server HTML containing `<marimo-cell-output>` and `<marimo-ui-element><marimo-code-editor data-initial-value='"x = 1"'>`. `connectedCallback` or `handleSourceChanged` calls `extractRenderConfig`, and `findIslandCodeEditor` returns null. The code editor is dropped from the render, `codeCallback` falls back to the static code, and `extractIslandCodeFromEmbed` returns "" when there is no `<marimo-cell-code>`.

2. 🔴 Important `frontend/src/core/islands/parse.ts:457`: The tracked-mode lookup `embed.querySelector('marimo-code-editor[data-island-code-editor]')` also matches marked editors inside a nested island in the rendered output. After render, the output is no longer wrapped in `<marimo-cell-output>`, so nothing excludes it. An outer island with no editor of its own, or one whose output comes first in document order, picks up the nested island's editor. Fix: skip matches whose `closest(ISLAND_TAG_NAMES.ISLAND)` is not `embed`, or keep a direct reference to the tracked editor element (for example a WeakMap) instead of using a global attribute selector.

   Failure scenario: The outer island has `display_code=False`, and its output contains a rendered inner island with `display_code=True`, whose editor is marked. On a second `parseMarimoIslandApps`, `materializeIslandPayload(outer)` writes the outer cell's code into the inner island's editor `data-initial-value`. `handleSourceChanged` then renders a duplicate of the inner editor as the outer island's editor.

3. 🔴 Important `frontend/src/core/islands/components/web-components.tsx:196`: `trackIslandCodeEditor(this)` runs every time `extractRenderConfig` runs, including from `handleSourceChanged`. Marking happens only on the first call; after that the WeakSet short-circuits it. So whichever editor is (or is not) found on the first extraction is fixed for the life of the element. If the first extraction happens on a skeleton island (for example, the custom element connects before the payload is materialized and the editor markup arrives later), the island never picks up its code editor. Fix: let tracking re-mark when the source DOM is fresh (a `<marimo-cell-output>` is present), or only add to the WeakSet when an editor was actually marked.

   Failure scenario: The custom element is defined and connected before the editor markup is in the DOM (an island first rendered without an editor, with the editor added in later source). The later `handleSourceChanged` calls `findIslandCodeEditor`, which returns null because the element is already tracked and the new editor is unmarked. The editor is never rendered.

4. 🟣 Pre-existing `frontend/src/core/islands/parse.ts:500`: After render, `<marimo-cell-code>` is gone, so `extractIslandCodeFromEmbed` falls back to the marked editor's `data-initial-value`. That is the initial value, not what the user has typed (that lives in `UI_ELEMENT_REGISTRY`). The change didn't introduce this, but more code now goes through this path. Fix: when the editor's parent has an object-id, look up its current value in the registry, as `codeCallback` does.

   Failure scenario: A reactive island with `display_code=True` renders, the user edits code in the editor, and a later `initialize()` / `parseIslandElementsIntoApps` reads `island.code`. It gets the original source, not the edited code.

5. 🟡 Nit `frontend/src/core/islands/parse.ts:445`: The new doc comments on `findIslandCodeEditor` and `trackIslandCodeEditor` run to several paragraphs, and the new tests carry multi-line narrative comments. The repo convention asks for minimal comments. Fix: cut them to a one-line why.

   Failure scenario: Breaks AGENTS.md (imported by /CLAUDE.md via `@AGENTS.md`): "Comments should be very minimal. They should be used to explain the why, not the what... if you find the comment starts becoming verbose, consider refactoring the code."