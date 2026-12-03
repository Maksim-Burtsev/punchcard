## 🟡 Ship with care.

Nothing here has to block the merge, but #1 changes what existing Route and Mount subclasses do: requests they used to handle now get a 404, and nothing reports why. Settle #1 before release. #2 and #3 can land in this PR or follow it.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | Subclasses that match outside their declared `path` now return 404 without any error | `starlette/routing.py:679` |
| 2 | 🟡 DESIGN | The index caches `route.path`, but the staleness check only detects changes to the list | `starlette/_route_index.py:16` |
| 3 | 🟡 DESIGN | No test pins the index's dispatch behavior | `starlette/routing.py` |

---

### 🟡 1 · Subclasses that match outside their declared `path` now return 404 without any error

`starlette/routing.py:679` · Apps whose Route or Mount subclass widens matching (case-insensitive routes, regex routes, aliases, trailing-slash tolerance) start returning 404 after upgrading. Starlette raises no error and logs nothing.

`_candidate_routes` decides which bucket a route goes in using only its declared `path` and `param_convertors`. It never consults `path_regex` or `matches()`:

```python
                if isinstance(route, (Route, WebSocketRoute)):
                    if route.param_convertors:
                        route_index.add_prefix(index, route.path)
                    else:
                        route_index.add_exact(index, route.path)  # ← keyed on the declared string, not the regex
```

The PR states this contract in the docs at `docs/routing.md:279`:

```markdown
A `Route`, `WebSocketRoute`, or `Mount` subclass may narrow matching or add
values to the child scope. It must not match paths outside its declared `path`.
Implement `BaseRoute` directly when you need independent path-matching behavior.
```

I checked what happens to a subclass that breaks the contract. `CaseInsensitiveRoute` is a `Route` that recompiles `path_regex` with `re.IGNORECASE`. It is registered as `CaseInsensitiveRoute("/hello", ep, methods=["GET"])`. The script prints the status of `GET /HELLO` and `POST /HELLO`:

```pycon
# main
200 405
# this PR
404 404
```

The 405 turns into a 404 as well, because the route that would have reported a partial match is never asked. The `redirect_slashes` loop drops it the same way. A finder's run showed `/HELLO` going from 307 to 404 for `CaseInsensitiveRoute("/hello/")`. The docs line is the only place this contract is enforced, and Starlette is a published library whose subclasses live in other people's code. The only way out the PR offers is to reimplement `BaseRoute`, which means giving up `url_path_for` and everything else `Route` provides. Was a loud failure or an opt-out flag considered?

> 🔧 **Fix:** A subclass that matches outside its declared `path` must either fail visibly or be able to opt out of indexing. Subclasses that keep to their declared `path`, like the `AnnotatingRoute` in this PR's tests, should stay indexed.

---

### 🟡 2 · The index caches `route.path`, but the staleness check only detects changes to the list

`starlette/_route_index.py:16` · If code changes a route object in place after the first request, that route can no longer be reached, because the index never notices the change.

The staleness check compares the snapshot list to the live list:

```python
    def is_stale(self, routes: Sequence[object]) -> bool:
        return self._routes != routes
```

List comparison checks element identity first, then the routes' `__eq__`. Changing a route in place therefore leaves the list unchanged, and replacing a route with an equal one (same path and endpoint, different subclass) does too. The index keeps the key it took from the old `route.path`. I ran `Route("/old", ep)`, requested `/old`, then set `path` to `/new` and recompiled the regex with `compile_path`. The `GET /new` that followed returned 200 on main and 404 on this PR. On main, the route object's attributes were the only record of where it matched. Now the index holds a second copy that the check cannot keep current.

> 🔧 **Fix:** The index must either be rebuilt whenever a route's matching attributes change, or document that a route is frozen once it is registered. Rebuilding after list replacement or `reverse()` must keep working, as pinned by `test_router_rebuilds_route_index_after_routes_change`.

---

### 🟡 3 · No test pins the index's dispatch behavior

`starlette/routing.py` and `starlette/_route_index.py` change, and no test reaches these cases. I ran the three new tests and the new `/ws` assertion against main's plain loop, and all of them passed (8 passed).

| Case | Input | Expected |
|---|---|---|
| A 405 found in one group, with the full match in another | `Route("/r/{i}", methods=["GET"])`, then `Route("/r/1", methods=["POST"])`, request `POST /r/1` | 200 from the POST route, and a 405 when only the GET route exists |
| Slash redirect to a route in the prefix or fallback group | `Route("/users/{id}/")` with `GET /users/1`; `Mount("")` holding `/x/` with `GET /x` | 307 to the slash-terminated URL |
| Route appended after the index is built | one request, then `router.add_route("/late", ...)`, then `GET /late` | 200 |
| A fallback that is not a `Host` beats a later prefix or exact route | `Mount("", routes=[Route("/a", ...)])`, then `Route("/a", ...)` | the mount's response |
| WebSocket route in the prefix group | `WebSocketRoute("/ws/{id}")` with a connection to `/ws/1` | the connection is accepted |
| Contract violation from #1 | a Route subclass with a case-insensitive `path_regex` | whatever behavior #1 settles on, asserted |

> 🔧 **Fix:** Each row needs a test that fails on a wrong index (missing candidate, wrong merge order, stale snapshot). The three tests added in this PR must keep passing.

---

Out of scope, but worth a look: `Route("/a")` used to match `GET /a%0A`, because Python's `$` matches before a trailing newline. With the exact-path lookup that request now gets a 404, while routes with parameters still accept the trailing newline. Probably a harmless tightening, but the behavior is now inconsistent.
