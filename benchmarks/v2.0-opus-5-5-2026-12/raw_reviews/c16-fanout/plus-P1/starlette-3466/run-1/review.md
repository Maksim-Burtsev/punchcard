## 🟡 Ship with care.

Nothing here has to block the merge. The risk is that the new route index decides which routes can match from each route's declared `path`, while the routes themselves still decide with `path_regex`/`matches()`. The two already disagree, and when they do the request silently gets a 404. Fix #1 in this PR if you can, and answer #2 before release.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The index re-implements the path-matching rule, and its copy already disagrees with the route's regex | `starlette/_route_index.py:34` |
| 2 | 🔵 QUESTION | Route subclasses that match more broadly than their declared path now silently return 404 | `starlette/routing.py:679` |

---

### 🟡 1 · The index re-implements the path-matching rule, and its copy already disagrees with the route's regex

`starlette/_route_index.py:34` · A static `Route`/`WebSocketRoute` that `matches()` accepts can be removed from the candidates before `matches()` runs, and the request falls through to 404.

`RouteIndex.match` at `starlette/_route_index.py:34` finds static routes by looking up the exact string in a dict:

```python
        exact = self._exact.get(path)  # ← equality on the raw path string
        if exact is not None:
            groups.append(exact)
```

The route's own rule is still the regex that `compile_path` builds at `starlette/routing.py:161`. `Route.matches` uses it at `starlette/routing.py:247`:

```python
        path_regex += re.escape(path[idx:]) + "$"   # ← Python's `$` also matches before a trailing "\n"
```

So the rule "which paths reach this route" now lives in two places that must agree, and nothing checks that they do. A router with `Route("/users")` and a `CaseInsensitiveRoute("/docs")` (a `Route` subclass that recompiles its `path_regex` with `re.I`), driven through `TestClient`, gives:

```pycon
# main
>>> c.get("/users%0A").status_code, c.get("/DOCS").status_code
(200, 200)
# this PR
>>> c.get("/users%0A").status_code, c.get("/DOCS").status_code
(404, 404)
```

The newline case is arguably the better answer, but no one decided it. Any later change to `compile_path`, such as a case-insensitivity or trailing-slash option, would have to be mirrored in `RouteIndex`, or routes would 404 without any error.

> 🔧 **Fix:** For every built-in route, the candidates the index returns must be a superset of the routes whose `matches()` accepts the path. Get that from one source (the compiled pattern, or a route-provided key), not from a second parsing of `route.path`. Pin the trailing-newline case with a test either way, and keep the existing ordering and `redirect_slashes` behavior.

---

### 🔵 2 · Route subclasses that match more broadly than their declared path now silently return 404

`starlette/routing.py:679` · Users of the published package who subclass `Route`, `WebSocketRoute` or `Mount` and widen `matches()`/`path_regex` (case-insensitive, slash-tolerant) get 404 after upgrading, with no warning.

`Router._candidate_routes` indexes every instance of these classes by the declared `path`, whatever its `matches()` actually does:

```python
                if isinstance(route, (Route, WebSocketRoute)):  # ← subclasses included, overridden matches() ignored
                    if route.param_convertors:
                        route_index.add_prefix(index, route.path)
                    else:
                        route_index.add_exact(index, route.path)
```

The only enforcement is the new note at `docs/routing.md:279`:

```markdown
A `Route`, `WebSocketRoute`, or `Mount` subclass may narrow matching or add
values to the child scope. It must not match paths outside its declared `path`.
```

The diff documents this, so it is a question about the decision, not a defect report. Still, this tightens an existing public extension point in place, inside a change described as a performance improvement. A subclass that breaks the rule has no runtime signal, and the probe above shows it going from 200 to 404. Should a subclass that overrides `matches` stay a fallback candidate, or should the change ship with a deprecation and release note instead of a docs sentence?

> 🔧 **Fix:** A subclass written against the current contract must either keep resolving as it does on `main` or fail loudly on upgrade. Declared-path subclasses such as the new `AnnotatingRoute` test must stay indexed.

---

**How the three new tests and the added assert were checked:** a finder disabled the index and they all still passed. They pin preserved behavior, not the indexing. Existing tests do go red when the merge order or the `redirect_slashes` candidate scope is broken; I checked both with mutations.

**Two smaller behaviors that didn't make the cut:** the stale check compares the list against a snapshot, so changing a route's `path` in place after the first request isn't noticed. And assigning a tuple to `router.routes` rebuilds the index on every request.

No files were written to the repository, and the scratch worktrees have been removed.
