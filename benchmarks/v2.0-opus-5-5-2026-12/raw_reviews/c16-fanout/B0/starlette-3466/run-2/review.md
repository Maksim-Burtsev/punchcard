## 🟡 Ship with care.

Nothing here blocks the merge. #1 should still be fixed in this PR: the router now decides which routes to try from different route fields than the ones that do the matching, and when they disagree the request gets a 404 with no warning.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The index reads `route.path`, matching reads `path_regex`, and when they disagree the route silently 404s | `starlette/routing.py:674` |
| 2 | 🟡 DESIGN | The new index has no test for several of its ordering and lookup paths | `starlette/routing.py`, `starlette/_route_index.py` |

---

### 🟡 1 · The index reads `route.path`, matching reads `path_regex`, and when they disagree the route silently 404s

`starlette/routing.py:674` · Any route whose `path` no longer describes its `path_regex` is never tried, and the request gets a 404 instead of an error.

The new `Router._candidate_routes` at `starlette/routing.py:674` sorts each route into an index group using `path` and `param_convertors`, and nothing else:

```python
    def _candidate_routes(self, scope: Scope) -> Iterator[BaseRoute]:
        routes = self.routes
        if self._route_index.is_stale(routes):
            route_index = RouteIndex(routes)
            for index, route in enumerate(routes):
                if isinstance(route, (Route, WebSocketRoute)):
                    if route.param_convertors:
                        route_index.add_prefix(index, route.path)   # ← index key comes from `path`
                    else:
                        route_index.add_exact(index, route.path)
```

`Route.matches` at `starlette/routing.py:243` never reads `path`. It decides from `path_regex` alone:

```python
    def matches(self, scope: Scope) -> tuple[Match, Scope]:
        path_params: dict[str, Any]
        if scope["type"] == "http":
            route_path = get_route_path(scope)
            match = self.path_regex.match(route_path)   # ← matching comes from `path_regex`
```

The index is rebuilt only when the list changes. `RouteIndex.is_stale` at `starlette/_route_index.py:16` compares a shallow snapshot, so if a route object is edited in place after the first request, the index keeps the old key:

```python
    def is_stale(self, routes: Sequence[object]) -> bool:
        return self._routes != routes
```

I ran one script against both trees. It registers `CIRoute("/about")`, a `Route` subclass that recompiles `path_regex` with `re.I`, and `Route("/a")`. It then requests `/About` and `/a`, re-points the `/a` route to `/b` in place, and requests `/b`:

```pycon
# main
200
200
200
# this PR
404
200
404
```

The new paragraph in `docs/routing.md` forbids the first case, so the decision itself is settled. Two things are still open. First, existing subclasses that match more than their `path` (case-insensitive, alias or legacy paths) used to get a 200 and now get a 404, with no warning. Second, a route edited in place after startup now behaves one way or the other depending on whether a request has already come in. The underlying problem is that "which paths can this route match" now lives in two places, and only the route owns one of them.

> 🔧 **Fix:** the index key should come from the same place that does the matching, so they cannot drift apart. A route that cannot vouch for its key (overridden `matches` or `path_regex`) should be tried for every path, as `Host` already is. Plain `Route`, `WebSocketRoute` and `Mount` should keep their exact and prefix lookups.

---

### 🟡 2 · The new index has no test for several of its ordering and lookup paths

`starlette/routing.py` and `starlette/_route_index.py` change, and no test covers these cases:

| Case | Input | Expected |
|---|---|---|
| Redirect lookup uses `redirect_scope` | `Router([Route("/a", ep)])`, `GET /a/` without following redirects | 307 with `location` ending in `/a`. The existing redirect tests give the same candidates whether the lookup uses `scope` or `redirect_scope` |
| Prefix group comes before exact group, with no `Host` in front | `Router([Route("/r/{n}", P), Route("/r/item", E)])`, `GET /r/item` | the response comes from `P`. The new order test puts a match-everything `Host` first, so it only checks where the fallback group lands |
| First PARTIAL across groups sets the 405 `Allow` header | `Router([Route("/r/{n}", methods=["PUT"]), Route("/r/item", methods=["DELETE"])])`, `GET /r/item` | 405 with `allow: PUT` |
| Route appended after the first request | send a request, then `router.routes.append(Route("/late", ep))`, then `GET /late` | 200 |
| Route classification decides lookup | `test_route_subclass_uses_declared_path` uses a single route, so it goes through the length shortcut | a router with two or more routes where the subclass has to be found through its exact key |

> 🔧 **Fix:** each row has a test that fails if the index gets the corresponding ordering or lookup wrong; the existing routing tests keep passing.

---

Out of scope, but look at this: `compile_path` ends its regex with `$`, which also matches before a trailing `\n`. On `main`, `/a%0A` reaches `Route("/a")`. With this PR, the exact-key lookup returns 404 for parameterless routes, while routes with parameters still match. It is a pre-existing regex bug, but the PR makes the two kinds of route behave differently.
