## 🟡 Right shape, notes #1.

You can merge this. The fix belongs in the islands frontend lookup, and the one note below is local, reversible cleanup in a single module.

---

### 🟡 1 · The editor lookup's answer depends on a separate tracking call having run first

`frontend/src/core/islands/parse.ts:455` · `findIslandCodeEditor` uses one rule before `trackIslandCodeEditor` has run for an island (skip editors inside `<marimo-cell-output>`) and a different rule after it (only the marked editor counts). Any future caller has to know which lifecycle phase it's in, and the island's identity is stored in two places: a module `WeakSet` and a DOM attribute.

*Principle:* **Keep the complexity on the implementer's side of the interface**: John Ousterhout (*A Philosophy of Software Design*), Kent Beck (*Implementation Patterns*).

<details>
<summary>Evidence</summary>

At `frontend/src/core/islands/parse.ts:443-481`, a module-level flag changes what the exported lookup means, and a second exported function sets that flag:

```ts
const islandsWithTrackedCodeEditor = new WeakSet<Element>();   // ← home #1: "this island was tracked"
export function findIslandCodeEditor(embed: Element): HTMLElement | null {
  if (islandsWithTrackedCodeEditor.has(embed)) {               // ← rule B, only after track()
    return embed.querySelector<HTMLElement>(
      `${ISLAND_TAG_NAMES.CODE_EDITOR}[${ISLAND_DATA_ATTRIBUTES.CODE_EDITOR}]`,
  ...
export function trackIslandCodeEditor(embed: Element): HTMLElement | null {
  const editor = findIslandCodeEditor(embed);
  editor?.setAttribute(ISLAND_DATA_ATTRIBUTES.CODE_EDITOR, "");  // ← home #2: DOM marker
  islandsWithTrackedCodeEditor.add(embed);
```

At `frontend/src/core/islands/components/web-components.tsx:196`, the ordering is enforced only by a comment. The same method then looks the editor up twice more (`:204`, and `:290` via `getOptionalEditor`) and discards the editor that `trackIslandCodeEditor` returns:

```ts
    // Mark the code editor before rendering replaces the source DOM.
    trackIslandCodeEditor(this);          // ← must run first; return value dropped
    const optionalEditor = this.getOptionalEditor();
    ...
    const editorElement = findIslandCodeEditor(this);
```

`findIslandCodeEditor` is also called from `materializeIslandPayload` (`parse.ts:326`) and `extractIslandCodeFromEmbed` (`parse.ts:500`). Each of those calls gets rule A or rule B depending on whether the element has already mounted. The module-level `WeakMap` keyed by embed is an established pattern here (`retainedPayloadCellIds` at `:81`, `retainedIslandSources` at `:346`). So the issue isn't the storage choice. It's that one exported query returns phase-dependent answers and its setup step is exported separately.

</details>

> 🧭 **Alternative:** Make the lookup handle its own tracking. On its first structural lookup for an island, `findIslandCodeEditor` would record the result (the marked editor, or "no editor") in a single `WeakMap<Element, …>`. You could then drop the exported `trackIslandCodeEditor` and the ordering comment at `web-components.tsx:196`. `extractRenderConfig` would need just one lookup, and both the payload-materialization path and the re-initialization path must keep ignoring editor outputs.