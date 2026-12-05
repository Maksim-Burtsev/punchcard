## 🟠 Reshape #1 before merge.

Before this goes to `/punchcard`, make the Router stop deciding indexability with `isinstance` on `Route`/`WebSocketRoute`/`Mount`. Right now that check, plus a new docs-only rule, overrides the `matches()` method that subclasses already override.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟠 RESHAPE | Router narrows candidates by concrete type and bypasses overridden `matches()` | `starlette/routing.py:679` |
| 2 | 🟡 DESIGN NOTE | `RouteIndex` is a shallow half of a split: the Router holds the build policy and decodes its return type | `starlette/_route_index.py:22` |

---

### 🟠 1 · Router narrows candidates by concrete type and bypasses overridden `matches()`

`starlette/routing.py:679` · *Principle:* **Publish a contract at every boundary, and count observable behavior as part of it** — Dave Thomas & Andy Hunt (*The Pragmatic Programmer*), Titus Winters, Tom Manshreck & Hyrum Wright (*Software Engineering at Google*).

Until now, `BaseRoute.matches()` alone decided whether a route matched, and every route was asked. After this change, any subclass of `Route`, `WebSocketRoute` or `Mount` is filtered by its declared `path` string before its own `matches()` runs. Third-party subclasses outside this repo pay for that silently: a subclass that matches more widely than its template (case-insensitive paths, aliases, rewrites) now falls through to a 404 with no error. The only protection is a new docs paragraph at `docs/routing.md:280` ("It must not match paths outside its declared `path`"). The PR adds that rule to a published extension point with no deprecation path. Overriding `matches()` on a `Route` subclass is an established pattern in this repo; see `tests/middleware/test_opentelemetry.py:191`.

In `starlette/routing.py:679`, the Router decides by concrete class and reads route internals:

```python
            for index, route in enumerate(routes):
                if isinstance(route, (Route, WebSocketRoute)):      # ← subclass identity, not behavior
                    if route.param_convertors:                       # ← reads route internals
                        route_index.add_prefix(index, route.path)
                    else:
                        route_index.add_exact(index, route.path)
                elif isinstance(route, Mount):
                    route_index.add_prefix(index, route.path)
                else:
                    route_index.add_fallback(index)
```

The repo's own test suite already overrides `matches()` on a `Route` subclass (`tests/middleware/test_opentelemetry.py:191`):

```python
    class CountingRoute(Route):
        match_count = 0

        def matches(self, scope: Scope) -> tuple[Match, Scope]:   # ← the polymorphic seam the index now overrules
```

> 🧭 **Alternative:** Let each route report its own index key instead of having the Router check classes. For example, add a private `BaseRoute` hook that returns `None` (meaning fallback) by default. `Route`, `WebSocketRoute` and `Mount` implement it from the `path` and `param_convertors` they already compute. At minimum, a subclass whose `matches` is not the base class's own (`type(route).matches is not Route.matches`) should go to the fallback group. Then delete the docs paragraph at `docs/routing.md:279-281`. Built-in routes keep their indexed lookup, every existing subclass keeps the behavior it has today, and registration order stays first-wins.

---

### 🟡 2 · `RouteIndex` is a shallow half of a split: the Router holds the build policy and decodes its return type

`starlette/_route_index.py:22` · *Principle:* **Require each new module boundary to hide a nameable secret** — John Ousterhout (*A Philosophy of Software Design*), Kent Beck (*Implementation Patterns*).

The new module does not hide its own design. The Router has to know there are three groups (exact, prefix, fallback), fill each one in a loop it owns, and then check the concrete type and length of `match()`'s result to pick a fast path. Meanwhile, `RouteIndex` re-derives which segments are dynamic with a raw `"{"` scan. `compile_path`/`PARAM_REGEX` in `starlette/routing.py` already owns the path-template syntax. Anyone changing the grouping scheme, or the trie direction from #3339 the PR mentions, has to edit both files in lockstep. This is a note rather than a blocker because the module is private and every caller is in this build.

In `starlette/_route_index.py:22`, the index re-parses template syntax:

```python
    def add_prefix(self, index: int, path: str) -> None:
        segment = path.lstrip("/").partition("/")[0]
        if not segment or "{" in segment:          # ← second definition of "dynamic segment" beside PARAM_REGEX
            self._fallback.append(index)
```

In `starlette/routing.py:689`, the Router interprets the index's return representation:

```python
        candidates = self._route_index.match(get_route_path(scope))
        if isinstance(candidates, Sequence) and len(candidates) == len(routes):   # ← caller decodes list-vs-heapq.merge
            return iter(routes)
        return (routes[index] for index in candidates)
```

> 🧭 **Alternative:** Give the index one entry point that takes route entries and returns candidate routes, e.g. `RouteIndex(routes)` building itself and `candidates(path) -> Iterator[BaseRoute]`. Then the group layout, the full-list fast path and the staleness snapshot all live in one module. Each route supplies its own static first segment (from card 1's hook, using the parse `compile_path` already did), so the `"{"` scan can be deleted. Registration order and the lazy rebuild after mutations to `Router.routes` must keep working.