## 🟡 Ship with care.

Nothing here blocks the merge. Findings #1 and #2 are design problems in how the index decides which routes are candidates and when it rebuilds; fix them in this PR if you can. #3 lists tests that would show the index is actually being used.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The index works out which paths a stock `Route` can match separately from its regex, and the two already disagree | `starlette/routing.py:674` |
| 2 | 🟡 DESIGN | The staleness check compares the list, not the fields the index was built from | `starlette/_route_index.py:16` |
| 3 | 🟡 DESIGN | No test goes red if dispatch goes back to a linear scan | `tests/test_routing.py` |

---

### 🟡 1 · The index works out which paths a stock `Route` can match separately from its regex, and the two already disagree

`starlette/routing.py:674` · Routes that the old scan would have matched are now skipped and the request gets a 404. This happens with a plain `Route`, not only with the subclasses the new docs paragraph rules out.

`_candidate_routes` decides where each route goes from the `route.path` string. It does not consult `path_regex`, which `matches()` actually uses:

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
                        route_index.add_exact(index, route.path)   # ← string equality decides candidacy
```

The regex that `Route.matches` uses comes from `compile_path` at `starlette/routing.py:160`. It ends in `$`, and in Python `$` also matches just before a final `\n`:

```python
    else:
        path_regex += re.escape(path[idx:]) + "$"
```

So the index is no longer a superset of what `matches()` accepts. I ran the same requests against both trees:

```pycon
# main
GET /users%0A -> 200
GET /users%0A on POST-only -> 405
# this PR
GET /users%0A -> 404
GET /users%0A on POST-only -> 404
```

Rejecting a trailing newline may well be the better behaviour. But it is an unannounced change, and it shows the structural problem: two derivations of "what this route matches" will drift again with the next change to `compile_path` or the convertors. The same gap makes a plain `Route` whose `path_regex` was reassigned (for example, made case-insensitive) silently return 404. A finder reproduced this on both trees.

> 🔧 **Fix:** Derive each route's index key from the same source as its `path_regex`, so every path `matches()` accepts is also a candidate. Pin that with a test that checks base and head agree on edge inputs such as `%0A`. If the newline behaviour change is intended, state it in the PR and cover it with its own test.

---

### 🟡 2 · The staleness check compares the list, not the fields the index was built from

`starlette/_route_index.py:16` · The index is a cached copy of each route's `path`, `param_convertors` and class. Its freshness check cannot see any of those change, and for non-list `routes` it never sees the index as fresh.

`is_stale` compares a shallow snapshot with list equality:

```python
    def is_stale(self, routes: Sequence[object]) -> bool:
        return self._routes != routes
```

List equality checks identity first, so a route whose `path` and `path_regex` were reassigned in place compares equal to itself. The index keeps the old key. I mutated a route to `/z` after one request: main served `GET /z` with 200, this PR returned 404. In the other direction, `list != tuple` is always true. After `router.routes = tuple(router.routes)`, `is_stale` still returned `True` right after a rebuild, so the index is rebuilt on every request and the speed-up is lost without any visible sign. A finder also showed that a `dict_values` assigned to `routes` raises `TypeError` once dispatch indexes `routes[index]`; main only iterated it.

> 🔧 **Fix:** The freshness check must cover what the index was built from (route identity plus the path data it read), and must reach a fresh state for any `Sequence` assigned to `routes`. Rebuilding after `append`, `insert`, `reverse` and replacing an item must keep working.

---

### 🟡 3 · No test goes red if dispatch goes back to a linear scan

`starlette/routing.py` and `starlette/_route_index.py` change. A finder replaced `_candidate_routes` with `iter(self.routes)` and all four new or edited tests still passed. It also found that `test_router_preserves_order_across_index_groups` selects all three routes, so the "every route is a candidate" shortcut takes over and order is never checked on a subset of routes. These cases have no test:

| Case | Input | Expected |
|---|---|---|
| a route under another prefix is not consulted | a spy `Route("/a")` that records calls, then `Route("/b")`; `GET /b` | the spy's `matches()` is never called |
| prefix route registered before an exact sibling, with fewer candidates than routes | `Route("/a/{x}")`, `Route("/a/b")`, `Route("/z")`; `GET /a/b` | the response comes from `/a/{x}` |
| 405 across groups | `Route("/items/{id}", methods=["GET"])`, then `Route("/items/1", methods=["POST"])`; `PUT /items/1` | 405 with `Allow: GET, HEAD` |
| Mount takes priority over a later exact route | `Mount("/api", routes=[Route("/x")])`, then `Route("/api/x")`; `GET /api/x` | the response comes from the Mount |
| rebuild after `add_route` / `mount` following a first request | one request, then `router.add_route("/b", …)` and `router.mount("/m", …)` | `/b` and `/m/z` both return 200 |

> 🔧 **Fix:** Each row needs a test that fails when the index is replaced by a linear scan or when its group merge is broken. The existing routing tests must keep passing.

---

Out of scope: a `Router` subclass that skips `super().__init__` now fails with `AttributeError: _route_index`. That subclass would also have to set `middleware_stack` and the other attributes `__init__` assigns, so this risk was there before the change.
