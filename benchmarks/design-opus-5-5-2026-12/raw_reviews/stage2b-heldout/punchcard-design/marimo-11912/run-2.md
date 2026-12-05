## 🟡 Right shape, notes #1.

You can merge this. The fix is in the right place: it changes how the island finds its own code editor, not how outputs render. One non-blocking note: the fact that an island has been rendered is now kept in a side table that `findIslandCodeEditor` checks without its callers seeing it.

---

### 🟡 1 · `findIslandCodeEditor` silently switches modes based on hidden state that a different call sets

`frontend/src/core/islands/parse.ts:456` · *Principle:* **Keep the complexity on the implementer's side of the interface** — John Ousterhout (*A Philosophy of Software Design*), David Farley (*Modern Software Engineering*).

There are two ways to find the code editor. Before an island renders, it is found by position: the first editor that is not inside `<marimo-cell-output>`. After a render, it is found by a marker attribute. Which way runs depends on a module-level `WeakSet` that only `trackIslandCodeEditor` fills in. So the four callers of `findIslandCodeEditor` all depend on a rule they can't see: `trackIslandCodeEditor` must have run on this embed before the source DOM was replaced. That rule is only written down in a comment at `web-components.tsx:195`. Whoever adds a second render path, or another lookup in `parse.ts`, pays for it. `materializeIslandPayload` (`parse.ts:326`) already gets different answers for the same embed depending on whether `MarimoIslandElement` rendered it earlier.

`frontend/src/core/islands/parse.ts:455-460` checks a module-level set before deciding how to search:

```ts
export function findIslandCodeEditor(embed: Element): HTMLElement | null {
  if (islandsWithTrackedCodeEditor.has(embed)) {   // ← mode chosen by ambient state set elsewhere
    return embed.querySelector<HTMLElement>(
      `${ISLAND_TAG_NAMES.CODE_EDITOR}[${ISLAND_DATA_ATTRIBUTES.CODE_EDITOR}]`,
    );
  }
```

`frontend/src/core/islands/components/web-components.tsx:195-199` is the only place that sets it. It does so right next to the existing per-embed snapshot, `retainIslandSource`, which captures the same pre-render moment through a separate call:

```ts
    // Mark the code editor before rendering replaces the source DOM.
    trackIslandCodeEditor(this);                         // ← snapshot #1 (WeakSet + DOM marker)
    const optionalEditor = this.getOptionalEditor();
    const code = this.code;
    retainIslandSource(this, { code, output: initialOutput });  // ← snapshot #2 (WeakMap at parse.ts:346)
```

`parse.ts` now keeps three separate per-embed side tables for things that must survive a render: `retainedPayloadCellIds` (`:81`), `retainedIslandSources` (`:346`) and `islandsWithTrackedCodeEditor` (`:443`). This change adds the third one, and it is also the only one that changes how a lookup function behaves.

> 🧭 **Alternative:** Merge the two pre-render snapshots into one call. `retainIslandSource` (or a single `snapshotIslandSource(embed)`) would record the code, the output and the code-editor marker together. The "was this island rendered?" check would then be explicit: either a `retainedIslandSources.has(embed)` check inside `findIslandCodeEditor`, or a marker attribute on the `<marimo-island>` element itself, which can be seen in the DOM. That leaves one door for "facts captured before render" and removes the hidden ordering rule between `trackIslandCodeEditor` and later lookups. The current behavior must still hold: editors inside `<marimo-cell-output>` are never taken for the island's editor, whether before or after a render.