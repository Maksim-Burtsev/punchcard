## 🟡 Ship with care.

Nothing here blocks the merge. Before merging, the author should answer #1: matching is now decided by each route's `path` attribute instead of its `matches()` method, and nothing enforces that the two agree. #2 and #3 can land in this PR or in a follow-up.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔵 QUESTION | Any Route subclass is indexed by its `path`, so one that matches more than its `path` gets a silent 404 | `starlette/routing.py:679` |
| 2 | 🟡 DESIGN | The stale-index check watches the list but not the routes in it, so changing a route in place leaves it unreachable | `starlette/_route_index.py:16` |
| 3 | 🟡 DESIGN | The new tests pass with the index reverted, so nothing pins its behavior | `tests/test_routing.py` |

---

### 🔵 1 · Any Route subclass is indexed by its `path`, so one that matches more than its `path` gets a silent 404

`starlette/routing.py:679` · Users whose `Route`, `WebSocketRoute` or `Mount` subclass, or patched instance, matches more than its declared `path` now get a 404, with no warning and no error.

The index decides which routes are tried based only on the route's class and its `path` attribute, in `Router._candidate_routes` at `starlette/routing.py:679`:

```python
                if isinstance(route, (Route, WebSocketRoute)):
                    if route.param_convertors:
                        route_index.add_prefix(index, route.path)
                    else:
                        route_index.add_exact(index, route.path)   # ← keyed on .path; matches()/path_regex never consulted
```

The only statement of the new rule is the docs paragraph at `docs/routing.md:280`, "It must not match paths outside its declared `path`". `isinstance` opts every subclass into the index automatically, and there is no way to opt out. The probe below uses a `Route` subclass that recompiles `path_regex` with `re.I`. It ran against both trees:

```pycon
# main
ci 200
# this PR
ci 404
```

Built-in routes are affected too. A static `Route("/x")` used to match `/x%0A`, because `$` in a regex also matches before a trailing newline. On this PR the exact-path lookup misses it, and the 200 becomes a 404. A redirect through `redirect_slashes` becomes a 404 the same way. So the index does not always offer every route that `matches()` would accept, even for built-in routes.

> 🔧 **Fix:** Either something in code enforces that a route which can match outside its `path` never enters the exact or prefix groups (subclasses or patched instances that change matching fall back to "try for every path"), or the PR states plainly that this is a breaking change for such subclasses. Routes that follow the `path` contract keep their indexed fast path.

---

### 🟡 2 · The stale-index check watches the list but not the routes in it, so changing a route in place leaves it unreachable

`starlette/_route_index.py:16` · If code changes a route's path in place after the first request, that route returns a 404 at its new path. Before this PR the change took effect.

The staleness check in `RouteIndex.is_stale` at `starlette/_route_index.py:16` compares a copy of the route list with the current one:

```python
    def is_stale(self, routes: Sequence[object]) -> bool:
        return self._routes != routes   # ← same objects compare equal; their .path/.param_convertors aren't seen
```

The index caches values computed from each route's `path` and `param_convertors` (`starlette/routing.py:680-683`). Changing those attributes leaves the list equal to its copy, so the index is never rebuilt. In the probe, `r = Route("/a", ...)` served one request, then code set `r.path` and recompiled it to `/b`. The next request to `/b` returned 200 on main and 404 on this PR. The new test `test_router_rebuilds_route_index_after_routes_change` only covers replacing list entries, which is the one kind of change the check can see.

> 🔧 **Fix:** Either the index's cache key covers every route attribute it reads, or the docs state that routes must not change after their first request. Replacing or reordering list entries must still trigger a rebuild.

---

### 🟡 3 · The new tests pass with the index reverted, so nothing pins its behavior

`starlette/routing.py` and `starlette/_route_index.py` change, and no test covers these cases. I restored base `routing.py` in a scratch worktree, and all three new tests plus the edited websocket test still passed (`8 passed`). One mutant, replacing `heapq.merge` with exact-then-prefix concatenation, was caught only by `test_router` and `test_router_preserves_order_across_index_groups`. A mutant that concatenates the groups in the order fallback, exact, prefix would still pass that order test, because `Host` sits at index 0.

| Case | Input | Expected |
|---|---|---|
| Order between prefix and exact groups, with no fallback | `Route("/resource/{name}")` then `Route("/resource/item")`, GET `/resource/item` | the parameter route answers |
| A Mount whose first segment is a parameter goes to fallback | `Mount("/{tenant}/api", ...)` before `Route("/x/api")`, GET `/x/api` | the Mount answers |
| WebSocket and HTTP routes sharing one exact path | `WebSocketRoute("/ws")` then `Route("/ws")` | GET reaches the Route; a websocket connect reaches the WebSocketRoute |
| Slash redirect through the prefix group | `Host(...)` plus `Route("/a/{x}")`, GET `/a/1/` | 307 to `/a/1` |
| A route that matches more than its `path` (#1) | a subclass with a widened `path_regex` or `matches()` | whatever #1 decides, pinned either way |

> 🔧 **Fix:** Each row has a test that fails when the index logic is reverted or broken. The existing routing tests must keep passing.

---

Out of scope, but worth a look: if `router.routes` is assigned a tuple, a list copy never equals it, so the index is rebuilt on every request.
