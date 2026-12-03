## 🟡 Ship with care.

Nothing here has to block the merge. The route index now holds its own second definition of which paths each route can match, and it already disagrees with the route's regex; that, the question in #2 and the missing tests are worth settling in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The index re-derives each route's matching rule outside the route, and the two already disagree | `starlette/routing.py:674` |
| 2 | 🔵 QUESTION | Existing route subclasses that widen matching return a silent 404 after upgrade | `docs/routing.md:279` |
| 3 | 🟡 DESIGN | None of the new tests fail without the index, and none checks that it narrows | `tests/test_routing.py`, `starlette/_route_index.py` |

---

### 🟡 1 · The index re-derives each route's matching rule outside the route, and the two already disagree

`starlette/routing.py:674` · A plain, unsubclassed `Route` now loses requests to a later route that it used to win, because `Router` decides which routes are candidates from `route.path` while each route still decides a match with its own regex.

The new `Router._candidate_routes` at `starlette/routing.py:674` classifies routes by their concrete type and declared path string:

```python
    def _candidate_routes(self, scope: Scope) -> Iterator[BaseRoute]:
        routes = self.routes
        if self._route_index.is_stale(routes):
            route_index = RouteIndex(routes)
            for index, route in enumerate(routes):
                if isinstance(route, (Route, WebSocketRoute)):
                    if route.param_convertors:
                        route_index.add_prefix(index, route.path)
                    else:
                        route_index.add_exact(index, route.path)   # ← "static route matches exactly this string"
                elif isinstance(route, Mount):
                    route_index.add_prefix(index, route.path)
                else:
                    route_index.add_fallback(index)
            self._route_index = route_index
```

The route itself still answers the same question with the regex that `compile_path` builds at `starlette/routing.py:161`. That regex ends in `$`, and in Python `$` also matches just before a trailing newline:

```python
        path_regex += re.escape(path[idx:]) + "$"
```

The two rules therefore disagree on `/users%0A`. I ran the same router against both trees: `Router([Route("/users", static), Route("/{name}", param)])`, with a request to `/users%0A`.

```pycon
# main
200 static
# this PR
200 param:'users\n'
```

That newline case is just the first disagreement found. Every future change to `compile_path`, to a convertor, or to how `Route`, `Mount` or `WebSocketRoute` matches now also needs a matching edit in the `isinstance` chain in `Router`. That edit can only be made correctly by someone who knows the chain exists. The same split is why a route moved in place (by reassigning `path` and `path_regex`) still serves on main but returns 404 here: the staleness check compares route objects by identity, not their paths.

> 🔧 **Fix:** Exactly one place decides what a route can match: either each route declares its own index key, or that key is derived from the same compiled pattern the route matches with. First-registered-wins and the existing 404/405 behaviour must keep working.

---

### 🔵 2 · Existing route subclasses that widen matching return a silent 404 after upgrade

`docs/routing.md:279` · Apps that subclass `Route` or `Mount` and override `matches()` to accept more paths now get a 404 with no error, warning or deprecation step.

The PR adds this new rule to the docs:

```markdown
A `Route`, `WebSocketRoute`, or `Mount` subclass may narrow matching or add
values to the child scope. It must not match paths outside its declared `path`.
Implement `BaseRoute` directly when you need independent path-matching behavior.
```

Before this change, no documentation, test or release note set that limit. The finders checked the base docs and release notes. In the base tree, only test code overrides `matches()` on a `Route` subclass, and that subclass narrows rather than widens. I ran a case-insensitive subclass against both trees: it lowercases `scope["path"]` and then calls `super().matches()`, with a request to `/USERS`.

```pycon
# main
200 static
# this PR
404 Not Found
```

The finders reproduced the same break for an alias-path override, an `re.I` `path_regex`, a `Mount` subclass reached at `/STATIC/x`, and a subclass that accepts a trailing slash, which now gets a 307 redirect instead of a 200. Starlette is a published package, so these subclasses live in code this PR cannot update. The only way out is to rewrite them on `BaseRoute`, and nothing tells their owners that they need to.

> 🔧 **Fix:** Decide whether this restriction ships as a breaking change with a release note, or whether a route that changes how matching works can stay a candidate for every path. Either way, a subclass that only narrows matching keeps working unchanged.

---

### 🟡 3 · None of the new tests fail without the index, and none checks that it narrows

The new tests cover `starlette/routing.py` and `starlette/_route_index.py`, but they don't catch a broken index. The three new tests plus the new `/ws` assertion all pass on the base tree, which has no index (run result: `8 passed`). Separately, when `RouteIndex.match` was changed to return every index, so that every request scans every route, all of `tests/test_routing.py` still passed (`90 passed`). These cases are not tested:

| Case | Input | Expected |
|---|---|---|
| Index narrows candidates | 3 routes `/a`, `/b`, `/c/{x}` that record `matches()` calls; GET `/b` | only `/b`'s `matches()` is called |
| Redirect lookup across groups | `Router([Route("/a/", ok)])`, GET `/a` without following redirects | 307 to `http://testserver/a/` (the reverse case, `Route("/a")` with GET `/a/`, too) |
| Rebuild after a late `add_route` | serve one request, then `router.add_route("/late", ok)`, GET `/late` | 200 |
| Order when the exact route comes first | `Route("/resource/item", "exact")`, `Host("testserver", "fallback")`, `Route("/resource/{name}", "prefix")`; GET `/resource/item` | `"exact"` |
| Param in the first segment goes to fallback | `Route("/static/{p}", "prefix")` then `Route("/{a}/x", "fallback")`; GET `/static/x` | `"prefix"` |
| Mount with an empty path registered before an exact route | `[Mount("", app=A), Route("/x", B)]`, GET `/x` | A handles it |
| `RouteIndex` merge order on its own | `add_fallback(0)`, `add_exact(1, "/a")`, `add_prefix(2, "/a")`, `add_exact(3, "/a")` | `list(match("/a")) == [0, 1, 2, 3]` |

> 🔧 **Fix:** Each row has a test that fails when the index is removed or broken, and the existing routing tests keep passing.
