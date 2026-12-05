## 🔴 Wrong shape. Talk before more code.

The fix puts a Tailwind-specific guess into Vitest's general file watcher, and that guess overrides Vite's record of which files a stylesheet depends on. Agree on where the opt-out should live before changing more code.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 WRONG SHAPE | The general watcher drops real stylesheet dependencies based on file type | `packages/vitest/src/node/watcher.ts:203` |
| 2 | 🟠 RESHAPE | One project's dependency links are cut based on another project's imports | `packages/vitest/src/node/watcher.ts:205` |

---

### 🔴 1 · The general watcher drops real stylesheet dependencies based on file type

`packages/vitest/src/node/watcher.ts:203` · Every Vitest user who relies on stylesheet output now gets stale results: browser tests that check styles or screenshots stop rerunning when a file the stylesheet depends on changes, whenever a JS module also imports that file.

*Principle:* **Fix the fault, not the symptom** — Steve McConnell (*Code Complete*), Mark Seemann (*Code That Fits in Your Head*).

<details>
<summary>Evidence</summary>

`handleFileChanged` walks importers in Vite's module graph. The diff adds a check based only on file type, and that check cuts the stylesheet link at `watcher.ts:203-211` and `watcher.ts:236`:

```ts
const skipStylesheets =
  !isCSSRequest(filepath) &&
  projects.some((project) => {            // ← any project, any environment
    ...some((importer) => !isCSSRequest(importer.url))
  })
...
if (!i.file || (skipStylesheets && isCSSRequest(i.url))) {   // ← link dropped
  return
}
```

The stylesheet → `button.ts` link exists because Vite tracks the stylesheet's dependencies in its module graph. It means "this stylesheet's output depends on this file". The new test fixture builds that link the standard way, through a PostCSS `dependency` message (`test/e2e/test/watch/file-watching.test.ts:92-118`). The description admits the stylesheet output does change ("Adding a class like `bg-red-500`… `card.test.ts` no longer reruns"). That admission supports this finding: the watcher knowingly throws away a dependency it was told about.

The fan-out actually happens one step later. Because the stylesheet is imported from a setup file, `handleSetupFile` (`watcher.ts:145-164`) reruns every test in the project. The patch instead cuts links at the point where the symptom shows up.

</details>

> 🧭 **Alternative:** Delete the `skipStylesheets` check so the watcher keeps following every module-graph link by default. Put the opt-out where the intent is known: an explicit config option or user-defined predicate, documented next to `watchTriggerPatterns` (`docs/config/watchtriggerpatterns.md`). Projects that don't use stylesheet output can then cut stylesheet links on purpose.

---

### 🟠 2 · One project's dependency links are cut based on another project's imports

`packages/vitest/src/node/watcher.ts:205` · In a multi-project workspace, whether project A follows its own stylesheet link now depends on project B's module graph. A styling-heavy project stops rerunning because an unrelated unit-test project happens to import the same source file.

*Principle:* **Keep strong agreement inside one boundary** — Robert C. Martin (*Clean Architecture*), Mark Richards & Neal Ford (*Fundamentals of Software Architecture*).

<details>
<summary>Evidence</summary>

`skipStylesheets` is computed once, as `projects.some(...)` across every project's environments (`watcher.ts:205-211`). It is then applied inside the per-project loop at `watcher.ts:215-236`. The new test treats this cross-project effect as intended (`file-watching.test.ts:142-151`). The `styled` project's `example.test.ts` imports a stylesheet that depends on `math.ts`, but it no longer reruns, because the separate `unit` project imports `math.ts` from JS. Each project's module graph is the authoritative record of its own dependencies, and this flag lets another project overrule it.

</details>

> 🧭 **Alternative:** If any stylesheet-skipping rule survives card #1, decide it per project, inside the `for (const project of projects)` loop, using only that project's `_getViteEnvironments()`. Rewrite the test at line 142 to check that the `styled` project still reruns.