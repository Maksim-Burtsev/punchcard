## 🔴 Wrong shape. Talk before more code.

The change puts a Tailwind-specific workaround into Vitest's generic watcher. It drops real stylesheet dependency edges for every project and CSS pipeline. A maintainer should decide whether that behavior change is acceptable before more code is written.

### 🔴 1 · Generic watcher drops real stylesheet dependency edges to work around Tailwind's broad source scanning

`packages/vitest/src/node/watcher.ts:203` · *Principle:* **Fix the fault, not the symptom** — Steve McConnell (*Code Complete*), Mark Seemann (*Code That Fits in Your Head*).

When a stylesheet's output depends on a source file, editing that file can now silently skip tests that import the stylesheet. Browser-mode users pay the most. In browser mode, Vitest always processes CSS because the page renders it, so a changed class really does change what those tests see.

At `packages/vitest/src/node/watcher.ts:201-211` and `:236`, the walk through the module graph now skips stylesheet importers. The rule is based on file extension and graph shape. It doesn't come from any signal about what the dependency means:

```ts
    // a stylesheet can depend on any file, like the sources Tailwind scans for class names.
    // following it from an imported file would rerun every test that imports the stylesheet
    const skipStylesheets =
      !isCSSRequest(filepath) &&
      projects.some((project) => {                      // ← decided across ALL projects/environments
        return project._getViteEnvironments().some(({ moduleGraph }) => {
          return Array.from(moduleGraph.getModulesByFile(filepath) || []).some((mod) => {
            return Array.from(mod.importers).some((importer) => !isCSSRequest(importer.url))
          })
        })
      })
...
            if (!i.file || (skipStylesheets && isCSSRequest(i.url))) {   // ← valid edge discarded
```

`packages/vitest/src/node/config/resolveConfig.ts:818-821` shows that, in browser mode, these edges carry real content:

```ts
  if (resolved.browser.enabled) {
    // browser mode renders real CSS in the page
    resolved.css = true
  }
```

The decision is also shared across projects. Because the flag is computed with `projects.some(...)`, an import in one project can turn off the stylesheet edge in another. The new test "editing source file a stylesheet of another project depends…" checks for exactly this: the `unit` project's import of `math.ts` stops the `styled` project from rerunning `example.test.ts`.

The heuristic also misses the case it is meant for: the PR's own table shows that a scanned `README.md` still reruns every test. The PR description calls the stale `card.test.ts` a trade-off. That is evidence that information is lost for every caller, not a reason to accept it.

The root cause is how broadly Tailwind registers dependencies, which is upstream of the watcher. The documented watch contract is that "every test whose imports reach that file reruns" (`docs/guide/recipes/watch-templates.md:9`).

> 🧭 **Alternative:** Delete the `skipStylesheets` logic and leave the graph walk unchanged. There is already a user-controlled way to narrow reruns: `watchTriggerPatterns`. It is checked before the graph walk (`packages/vitest/src/node/watcher.ts:68-78`, `:88-90`), and the graph walk is skipped whenever a pattern matches. Add a Tailwind recipe to `docs/guide/recipes/watch-templates.md` that maps `src/**/*.ts` to its sibling test. If maintainers want this behavior built in, add an explicit opt-in option that is off by default, and make the decision for each project and environment rather than through `projects.some`. Either way, the following must keep working: stylesheet-to-stylesheet `@import` chains, `@config` files, and the default where any change that reaches a test reruns it.