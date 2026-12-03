## 🟡 Ship with care.

Nothing here blocks the merge, but three points are worth closing in this PR. The index decides which routes are asked by re-reading `route.path`, so it no longer agrees with the regex the route actually matches against (#1). The new rule for subclasses lands with no way to detect or opt out of it (#2). The tests added here also pass on `main`, so they would not catch the index ordering going wrong (#3).

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The index works out what a route matches from `route.path`, and already disagrees with `path_regex` on stock routes | `starlette/routing.py:674` |
| 2 | 🔵 QUESTION | Existing `Route`/`Mount` subclasses that match more than their `path` now quietly return 404 | `docs/routing.md:280` |
| 3 | 🟡 DESIGN | The new tests pass unchanged on `main`, so none of them pins the index | `tests/test_routing.py` |

---

### 🟡 1 · The index works out what a route matches from `route.path`, and already disagrees with `path_regex` on stock routes

`starlette/routing.py:674` · A request can now get a different answer depending on which index group its route landed in, because the rule for which paths a route matches is now kept in two places.

The router puts each route into a group from outside the route, by checking its class and its declared path string. In `_candidate_routes` at `starlette/routing.py:674`:

```python
    def _candidate_routes(self, scope: Scope) -> Iterator[BaseRoute]:
        routes = self.routes
        if self._route_index.is_stale(routes):
            route_index = RouteIndex(routes)
            for index, route in enumerate(routes):
                if isinstance(route, (Route, WebSocketRoute)):
                    if route.param_convertors:
                        route_index.add_prefix(index, route.path)   # ← key derived from the path string
                    else:
                        route_index.add_exact(index, route.path)    # ← exact string equality
```

The route itself still matches with the regex that `compile_path` builds at `starlette/routing.py:161`. That regex ends in `$`, which in Python also matches just before a trailing newline:

```python
        path_regex += re.escape(path[idx:]) + "$"
```

So the exact group (string equality) and the prefix group (regex) now give different answers for the same kind of input. The probe below registers a case-insensitive `Route` subclass `CIRoute("/about")`, then `Route("/users")` and `Route("/items/{id}")`, and requests `/ABOUT`, `/users%0A` and `/items/1%0A`. It was run in both trees:

```pycon
# main
200 200 200
# this PR
404 404 200
```

The newline behavior on `main` may well be a bug nobody wants to keep. The point is that the index now holds a second copy of the matching rule. The two copies already disagree on stock routes, and every future change to `compile_path` or to a route's `matches()` will have to be mirrored in `RouteIndex`.

> 🔧 **Fix:** Routes with and without parameters should accept the same set of request paths as before. The route that owns the regex should decide what key it is indexed under, instead of the router re-deriving the key from `path`. First-registered-wins and the benchmarked lookups must keep working.

---

### 🔵 2 · Existing `Route`/`Mount` subclasses that match more than their `path` now quietly return 404

`docs/routing.md:280` · Apps that subclass `Route` or `Mount` to match more than the declared path (case-insensitive paths, aliases, locale prefixes) go from 200 to 404 after upgrading, with no error or warning.

The diff adds this rule to the docs at `docs/routing.md:280`:

```markdown
values to the child scope. It must not match paths outside its declared `path`.
```

Base Starlette allowed this, and the index enforces the new rule only by never calling `matches()` for those requests. In the `RouteIndex.match` lookup at `starlette/_route_index.py:34`, a route is reached only through its exact path or its first segment:

```python
        exact = self._exact.get(path)
```

The finders ran four such subclasses against both trees, and each went from 200 on `main` to 404 on this PR:
- a `re.I` route (`GET /about` for `CIRoute("/About")`)
- a `matches()` override that strips a locale prefix (`GET /fr/home`)
- an alias regex (`GET /signin` for `/login`)
- a `re.I` mount (`GET /api/x` for `CIMount("/API")`)

The redirect-slash 307 and 405 detection are lost the same way for these routes. A `matches()` override with side effects, such as counting or tracing, is also no longer called for non-candidate routes.

The only escape the docs offer is to drop down to `BaseRoute`, which means giving up the `Route` machinery entirely. Starlette is a published package, so was a silent break for these users intended, or should a subclass be able to opt out of indexing, or be detected and put in the fallback group?

> 🔧 **Fix:** A subclass that widens matching should either keep working (it lands in the always-asked group) or fail loudly. A subclass that stays within its declared path should keep the fast path.

---

### 🟡 3 · The new tests pass unchanged on `main`, so none of them pins the index

`tests/test_routing.py` changes, but none of the new tests goes red if the change is reverted. A finder copied the PR's test file onto `main` and ran the three new tests plus `test_router_add_websocket_route`, and they all passed. They only fail if the index is broken, and these cases are not covered:

| Case | Input | Expected |
|---|---|---|
| Exact vs prefix order, with no fallback route | `[Route("/resource/{name}", "prefix"), Route("/resource/item", "exact")]`, `GET /resource/item` | `"prefix"` (first registered wins) |
| A Mount registered before a Route | `[Mount("/a", app=A), Route("/a/b", B)]`, `GET /a/b` | served by `A` |
| A 405 where the matching routes are in different groups | `[Route("/a/{x}", methods=["POST"]), Route("/a/b", methods=["GET"])]`, `PUT /a/b` | 405 with `allow: POST` |
| redirect_slashes into the exact group | `Router([Route("/func", ...)])`, `GET /func/` with redirects off | 307 to `/func` |
| Trailing-newline path (#1) | `Route("/x")`, `GET /x%0A` | whichever status is intended, the same for routes with and without parameters |
| A widening subclass (#2) | `re.I` subclass `CIRoute("/About")`, `GET /about` | the intended outcome, pinned |
| Unit tests for `RouteIndex` | groups for `"/"`, `""`, `"/{p}"` and `"/v{n}/x"` | each goes to the fallback group, and the merge comes out in registration order |

> 🔧 **Fix:** Each row has a test that goes red if the index groups or merge order are wrong, and the existing routing tests keep passing.
