## 🟡 Ship with care.

Nothing here corrupts data or breaks a route that follows the new docs. Still, card #1 should be fixed in this PR: the index works out which paths a route can match by its own rule, and that rule already disagrees with `matches()` on plain `Route` objects. Card #2 needs an answer from the author before release.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The index decides which paths a route can match from outside the route, and already disagrees with `matches()` | `starlette/routing.py:679` |
| 2 | 🔵 QUESTION | Existing `Route`/`Mount` subclasses that widen matching start returning 404 silently, with no warning | `docs/routing.md:279` |
| 3 | 🟡 DESIGN | The index is treated as current based on the routes' `__eq__`, so a route changed in place is never re-indexed | `starlette/_route_index.py:16` |
| 4 | 🟡 DESIGN | The ordering and rebuild paths the index adds have no test that fails without them | `starlette/_route_index.py`, `starlette/routing.py` |

---

### 🟡 1 · The index decides which paths a route can match from outside the route, and already disagrees with `matches()`

`starlette/routing.py:679` · Requests that a route's own `matches()` accepts now get a 404, because the router never asks that route.

`Router._candidate_routes` sorts each route into a group using its type, `route.path` and `param_convertors`:

```python
                if isinstance(route, (Route, WebSocketRoute)):
                    if route.param_convertors:
                        route_index.add_prefix(index, route.path)
                    else:
                        route_index.add_exact(index, route.path)   # ← string equality on the declared path
                elif isinstance(route, Mount):
                    route_index.add_prefix(index, route.path)
```

The route itself still decides by its compiled regex, in `Route.matches` at `starlette/routing.py:247`:

```python
            match = self.path_regex.match(route_path)   # ← the real matching rule
```

Two descriptions of the same match set now exist, and they already disagree for plain `Route` objects that the docs contract does not cover. One case is the `$`-before-newline behaviour of `compile_path`. The other is a `path_regex` set after construction. The script below ran in both trees; `ok = PlainTextResponse("ok")`:

```pycon
>>> client = TestClient(Router([Route("/users", ok)]))
>>> client.get("/users%0A").status_code
200   # main
404   # this PR
>>> route = Route("/a", ok); route.path_regex = re.compile("^/b$")
>>> TestClient(Router([route])).get("/b").status_code
200   # main
404   # this PR
```

Pass 2 also ran a `Route` subclass that does not call `Route.__init__`. That subclass has no `param_convertors`, so building the index raises `AttributeError` and every HTTP request to that router fails. On main, the unrelated `GET /y` returned 200.

Because the router branches on `isinstance`, a custom `BaseRoute` also has no way to join the index. The router will have to keep this rule in step with every future change to route matching.

> 🔧 **Fix:** Each route type should own what it reports to the index, taken from the same source `matches()` uses. A route that cannot report it should stay in the fallback group instead of breaking dispatch. The existing exact/prefix/fallback ordering must keep working.

---

### 🔵 2 · Existing `Route`/`Mount` subclasses that widen matching start returning 404 silently, with no warning

`docs/routing.md:279` · Downstream subclasses that match more than their declared path lose those matches in a minor release. Nothing raises or logs.

The diff adds this restriction to the published docs:

```markdown
A `Route`, `WebSocketRoute`, or `Mount` subclass may narrow matching or add
values to the child scope. It must not match paths outside its declared `path`.
```

A case-insensitive subclass shows the effect. It calls `super().__init__` and then recompiles `path_regex` with `re.I`. It ran in both trees:

```pycon
>>> TestClient(Router([CIRoute("/About", ok)])).get("/about").status_code
200   # main
404   # this PR
```

The finders also confirmed the same 200 → 404 change for a route that tolerates a trailing slash (with `redirect_slashes=False`) and for a `Mount` subclass that maps `/latest/*` to `/v1/*`. When Starlette has changed behaviour before, it has warned first, for example the `StarletteDeprecationWarning` for generator lifespans at `starlette/routing.py:595`. Starlette is a published package, so these subclasses live in other repositories that this change cannot update. Is the silent break intended, or should subclasses that override `matches` (or replace `path_regex`) stay in the fallback group or warn for one release first?

> 🔧 **Fix:** A subclass written before this change either keeps matching as it did or gets a deprecation signal before it starts returning 404. Subclasses that follow the contract stay indexed.

---

### 🟡 3 · The index is treated as current based on the routes' `__eq__`, so a route changed in place is never re-indexed

`starlette/_route_index.py:16` · If a route already in the list is changed in place, it keeps returning 404 for its new path for the life of the router.

To decide whether to rebuild, the router compares the live list with a shallow copy taken at build time:

```python
    def is_stale(self, routes: Sequence[object]) -> bool:
        return self._routes != routes
```

The copy holds the same route objects, so the comparison matches on identity and can never notice a change to `route.path`, `path_regex` or `param_convertors`. It also relies on each class's `__eq__` happening to mean "indexes the same way". A custom `__eq__` hides a swap: pass 1 got 200 on main and 404 on this PR. This ran in both trees:

```pycon
>>> r = Route("/old", ok); c = TestClient(Router([r])); c.get("/old")
>>> r.path = "/new"; r.path_regex, r.path_format, r.param_convertors = compile_path("/new")
>>> c.get("/new").status_code
200   # main
404   # this PR
```

If `router.routes` is set to a tuple, the comparison is always unequal. The finders counted one full rebuild per request in that case.

> 🔧 **Fix:** The index's validity should depend on something the router controls, not on the routes' `__eq__`. Changing the list (append, insert, replace, reverse) must still trigger a rebuild, and a non-list sequence must not rebuild on every request.

---

### 🟡 4 · The ordering and rebuild paths the index adds have no test that fails without them

`starlette/_route_index.py` and `starlette/routing.py` change. Pass 3 changed the merge to always put prefix before exact; that change passed 143 of 145 tests in `tests/test_routing.py` and `tests/test_applications.py`, and the 2 failures came from a separate mutation in the same run. The cases below have no test:

| Case | Input | Expected |
|---|---|---|
| Prefix group registered before an exact route it also matches, with no fallback route in front | `[Route("/resource/{name}", A), Route("/resource/item", B)]`, `GET /resource/item`, and the same with the order reversed | A answers, and B answers when reversed |
| A `Mount` and an exact `Route` sharing a first segment | `[Mount("/users", app=A), Route("/users/me", B)]`, `GET /users/me` | A answers |
| `redirect_slashes` reaching an exact top-level route | `[Route("/about", A)]`, `GET /about/` | redirect to `/about` |
| A route inserted after the first request | request, then `router.routes.insert(0, Route("/x/{p}", A))`, `GET /x/y` | A answers |
| A subclass that widens matching beyond its declared path (card #2) | `CIRoute("/About")`, `GET /about` | whatever card #2 settles, pinned |

> 🔧 **Fix:** Each row needs a test that fails when the index's merge order, rebuild check, or redirect lookup is broken, while main's behaviour for every other case is kept.
