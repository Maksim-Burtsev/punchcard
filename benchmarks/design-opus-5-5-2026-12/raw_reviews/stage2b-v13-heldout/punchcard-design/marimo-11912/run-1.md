## 🟡 Right shape, notes #1.

The fix sits in the right place and is safe to merge. One non-blocking cleanup: `findIslandCodeEditor` only gives the right answer after rendering if something called `trackIslandCodeEditor` first, and nothing in the API enforces that order.

---

### 🟡 1 · Island code-editor lookup depends on an unenforced "track before render" call

`frontend/src/core/islands/parse.ts:455` · `findIslandCodeEditor` is exported, but its result after rendering depends on a separate export having already put this island into a module-level `WeakSet`, so every future caller has to know that order.

*Principle:* **Keep complexity on the implementer's side of the interface** — John Ousterhout (*A Philosophy of Software Design*), Rebecca Wirfs-Brock & Alan McKean (*Object Design*).

<details>
<summary>Evidence</summary>

`frontend/src/core/islands/parse.ts:443-481`: the lookup works in one of two modes, chosen by ambient state that only `trackIslandCodeEditor` sets:

```ts
const islandsWithTrackedCodeEditor = new WeakSet<Element>();          // ← ambient mode flag
export function findIslandCodeEditor(embed: Element): HTMLElement | null {
  if (islandsWithTrackedCodeEditor.has(embed)) {                      // ← mode 2: marker only
    return embed.querySelector(`${CODE_EDITOR}[${CODE_EDITOR_ATTR}]`);
  }
  for (const editor of embed.querySelectorAll(CODE_EDITOR)) { ... }   // ← mode 1: positional rule
}
export function trackIslandCodeEditor(embed: Element) {
  const editor = findIslandCodeEditor(embed);
  editor?.setAttribute(ISLAND_DATA_ATTRIBUTES.CODE_EDITOR, "");
  islandsWithTrackedCodeEditor.add(embed);                            // ← only writer
}
```

`frontend/src/core/islands/components/web-components.tsx:196` is the only place that calls `trackIslandCodeEditor` (checked with a repo-wide grep). Its comment says it must run "before rendering replaces the source DOM". The other lookup callers are `materializeIslandPayload` at `parse.ts:326` and `extractIslandCodeFromEmbed` at `parse.ts:500`. They return the right editor after rendering only because the component layer happened to call `trackIslandCodeEditor` earlier. The DOM marker only lasts because `renderHTML(outerHTML)` copies the attribute into the rendered editor. That makes three facts that must agree: the `WeakSet` entry, the attribute, and attribute-preserving rendering.

</details>

> 🧭 **Alternative:** Have `findIslandCodeEditor` mark the editor and record the island on its first lookup, then delete the exported `trackIslandCodeEditor` and the call at `web-components.tsx:196`. That leaves one exported lookup with no ordering rule. Re-initializing an island that shows a `mo.ui.code_editor` output must still find only the cell's own code editor.