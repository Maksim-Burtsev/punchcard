## 🟡 Ship with care.

Nothing here blocks the merge. #1 and #2 are cases where the new index silently drops a route that `main` still serves. Close them in this PR if you can, or file them before routing grows further.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The index picks candidates from `route.path`, but routes still match on `path_regex`, and any gap between the two becomes a silent 404 | `starlette/routing.py:679` |
| 2 | 🟡 DESIGN | The index is only rebuilt when the routes list changes, not when a route in it changes | `starlette/_route_index.py:16` |
| 3 | 🟡 DESIGN | The new 404 cases have no test | `starlette/routing.py` |

---

### 🟡 1 · The index picks candidates from `route.path`, but routes still match on `path_regex`, and any gap between the two becomes a silent 404

`starlette/routing.py:679` · Any `Route` or `Mount` whose `path_regex` accepts more than its `path` string is never tried. The client gets a 404 and no error is raised anywhere.

The new `_candidate_routes` files each route under its declared `path` string: as an exact key, or under its first segment.

```python
if isinstance(route, (Route, WebSocketRoute)):
    if route.param_convertors:
        route_index.add_prefix(index, route.path)
    else:
        route_index.add_exact(index, route.path)   # ← key is the string, not the regex
```

Whether a route matches is still decided by the regex `compile_path` builds, which ends at `starlette/routing.py:161`:

```python
        path_regex += re.escape(path[idx:]) + "$"   # ← Python's `$` also accepts a trailing "\n"
```

So there are now two sources of truth for "which paths does this route serve", and they already disagree without any subclass involved. I ran the same script against both trees. The router was `Router([Route("/users", ep), Route("/items/{id}", ep)])` behind a `TestClient`. In the second line, each route's `path_regex` was recompiled with `re.I` first, which is the common recipe for case-insensitive routes.

```pycon
# main
GET /users%0A -> 200
GET /USERS -> 200
# this PR
GET /users%0A -> 404
GET /USERS -> 404
```

The new docs paragraph only binds subclasses. The `re.I` case here is a plain `Route`, and the newline case involves no customisation at all. A `Route` subclass that overrides `matches()` for an alias path also returns 404 now, where `main` returned 200. A subclass that accepts an optional trailing slash now gets a 307 redirect instead of a 200. The PR description already accepts this contract for subclasses, so the open point is that nothing enforces it or reports a violation.

> 🔧 **Fix:** Candidate selection and `matches()` must work from one definition of a route's paths. Where they can differ (a regex that is not the default one from `compile_path`, or an overridden `matches`), the route either goes to the fallback group or is rejected loudly when it is registered. Routes that keep the declared-path contract must stay indexed.

---

### 🟡 2 · The index is only rebuilt when the routes list changes, not when a route in it changes

`starlette/_route_index.py:16` · Changing a route after the app has served its first request leaves the index pointing at the route's old path. Some ways of assigning `routes` make every request pay for a rebuild or a deep comparison.

The freshness check compares the snapshot list with the live list by value:

```python
    def is_stale(self, routes: Sequence[object]) -> bool:
        return self._routes != routes   # ← compares the same objects, so in-place edits never show up
```

Python's list comparison skips elements that are the same object, so a route edited in place never makes the index stale. Continuing the script above on each tree, `router.routes[0]` was changed to `path = "/members"` with a matching `path_regex`, then requested:

```pycon
# main
GET /members -> 200
# this PR
GET /members -> 404
```

When the elements are not the same object, the check falls back to `Route.__eq__` at `starlette/routing.py:283`, which compares `path`, `endpoint` and `methods`:

```python
    def __eq__(self, other: Any) -> bool:
        return (
            isinstance(other, Route)
            and self.path == other.path
            and self.endpoint == other.endpoint
            and self.methods == other.methods
        )
```

A finder replaced `routes` with a new list of equal routes: 50 Mounts of 50 Routes each. Every request after that made 2,501 `Route.__eq__` calls on this PR and none on `main`. The reason is that `Mount` equality compares the nested routers, and an "equal" result never refreshes the snapshot. Assigning `router.routes` to a tuple makes the check true on every request, because a list never equals a tuple. The index is then rebuilt on every request, which the finder counted on this branch.

> 🔧 **Fix:** The snapshot detects changes by identity, with no per-request cost that grows with the number of routes. Editing a route already in the list either triggers a rebuild or is documented as unsupported. Adding a route after the first request must still rebuild the index.

---

### 🟡 3 · The new 404 cases have no test

`starlette/routing.py` and `starlette/_route_index.py` change. I swapped `main`'s `routing.py` into this PR's tree and ran the three new tests plus `test_router_add_websocket_route`. All 8 runs (four tests on two async backends) passed. For a performance change that is expected. However, the behaviour changes above have no test:

| Case | Input | Expected |
|---|---|---|
| Static path with an encoded trailing newline | `Route("/users")`, GET `/users%0A` | Whichever status is intended (200 or 404), stated in a test |
| Route whose regex accepts more than its declared path | `Route("/users")` with `path_regex` recompiled with `re.I`, GET `/USERS` | Served, or rejected loudly at registration, but never a silent 404 |
| Route edited after the first request | Serve one request, then change `routes[0].path` and its `path_regex` to `/members`, GET `/members` | 200, or the edit is rejected |

> 🔧 **Fix:** Each row gets a test that pins the intended result, so the next change to the index can't alter it silently.
