## 🔴 Wrong shape. Talk before more code.

Don't merge this as the default watcher behavior. Talk with maintainers about where Tailwind's broad dependency fan-out should be handled. Vitest's generic module-graph walk is the wrong place.

### 🔴 1 · The generic watcher drops real stylesheet dependency edges to work around one plugin's fan-out

`packages/vitest/src/node/watcher.ts:236` · *Principle:* **Fix the fault, not the symptom** — Steve McConnell (*Code Complete*), Mark Seemann (*Code That Fits in Your Head*).

`handleFileChanged` is the one graph walk every Vitest user relies on to decide which tests to rerun. This change makes it ignore any stylesheet importer whenever the changed file also has a non-CSS importer. Who pays is browser-mode users, and that is the mode the fix targets. In browser mode Vitest forces CSS processing on so stylesheets render in the page. There, tests that check computed styles or screenshots really do depend on the stylesheet's content, and after this change they stop rerunning.

The pruning is in the generic graph walk, keyed only on what kind of importer a file has, and it applies across every project and environment:

```ts
// packages/vitest/src/node/watcher.ts:203-211, 236
const skipStylesheets =
  !isCSSRequest(filepath) &&
  projects.some((project) => {                       // ← one project's importer decides for all projects
    return project._getViteEnvironments().some(({ moduleGraph }) => {
      return Array.from(moduleGraph.getModulesByFile(filepath) || []).some((mod) => {
        return Array.from(mod.importers).some((importer) => !isCSSRequest(importer.url))  // ← a guess, not "does this test depend on CSS?"
      })
    })
  })
...
if (!i.file || (skipStylesheets && isCSSRequest(i.url))) {   // ← real edge silently dropped
```

Vitest's config resolution states that these edges matter in browser mode, in `packages/vitest/src/node/config/resolveConfig.ts:818-821`:

```ts
if (resolved.browser.enabled) {
  // browser mode renders real CSS in the page
  resolved.css = true
}
```

The cut isn't limited to Tailwind either. The new e2e fixture reproduces the problem with a plain PostCSS `type: 'dependency'` message. That is the standard way any PostCSS plugin declares an input, so every such plugin loses its edges too. The PR's Trade-off section admits that adding `bg-red-500` to `button.ts` changes `globals.css` but no longer reruns `card.test.ts`. That admission confirms the cost; it doesn't excuse it.

Vitest already has a way to override graph-based rerun selection. `getTestFilesFromWatcherTrigger` runs before the graph walk and skips it when a pattern matches (`packages/vitest/src/node/watcher.ts:88-91`):

```ts
const testFiles = this.getTestFilesFromWatcherTrigger(id)
if (testFiles) {
  this.scheduleRerun(id)        // ← user-declared mapping bypasses handleFileChanged entirely
} else {
```

> 🧭 **Alternative:** Remove the `skipStylesheets` pruning from `handleFileChanged` so the graph walk keeps following every dependency it records. Handle the Tailwind case with an explicit opt-in instead:
> - document a `watchTriggerPatterns` recipe (for example, component file → its own test file), or
> - add a named, opt-in setting.
>
> If maintainers want pruning on by default, base it on whether the project actually processes CSS, the `css` setting checked by `shouldProcessCSS` in `packages/vitest/src/node/plugins/cssEnabler.ts:37`, rather than on whether the importer looks like CSS. Either way, a component edit that changes the rendered stylesheet must still rerun browser tests that import that stylesheet.