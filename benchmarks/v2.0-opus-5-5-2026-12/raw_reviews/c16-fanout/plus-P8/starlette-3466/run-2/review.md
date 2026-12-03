## 🟡 Ship with care.

Nothing blocks the merge. Both findings should still be fixed in this PR. The main risk is in #1: `Route` subclasses that override how a path matches now return 404, and nothing reports why.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The router now decides which paths a route can match, so subclasses that override matching silently 404 | `starlette/routing.py:674` |
| 2 | 🟡 DESIGN | The new routing index's ordering and rebuild behavior have no test that tells head from base | `tests/test_routing.py` |

---

### 🟡 1 · The router now decides which paths a route can match, so subclasses that override matching silently 404

`starlette/routing.py:674` · Any `Route`, `WebSocketRoute` or `Mount` subclass that changes `matches()` or `path_regex` stops receiving requests, and no error or warning explains why.

Until this change, `Route.matches()` was the only place that decided which paths a route accepts. It still compiles and applies its own regex at `starlette/routing.py:241`:

```python
        self.path_regex, self.path_format, self.param_convertors = compile_path(path)

    def matches(self, scope: Scope) -> tuple[Match, Scope]:
        path_params: dict[str, Any]
        if scope["type"] == "http":
            route_path = get_route_path(scope)
            match = self.path_regex.match(route_path)   # ← the route's own definition of "what I match"
```

The diff adds a second copy of that knowledge in the router. `_candidate_routes` at `starlette/routing.py:674` files each route by checking its class with `isinstance` and reading `path` and `param_convertors`. It never reads `path_regex` or `matches()`:

```python
    def _candidate_routes(self, scope: Scope) -> Iterator[BaseRoute]:
        routes = self.routes
        if self._route_index.is_stale(routes):
            route_index = RouteIndex(routes)
            for index, route in enumerate(routes):
                if isinstance(route, (Route, WebSocketRoute)):   # ← every subclass is treated as the base class
                    if route.param_convertors:
                        route_index.add_prefix(index, route.path)
                    else:
                        route_index.add_exact(index, route.path)   # ← reachable only by this literal string
```

I tested a common case-insensitive recipe: a `CaseInsensitiveRoute("/users", users, methods=["GET"])` that recompiles `self.path_regex` with `re.IGNORECASE`. I sent `GET /USERS` and then `POST /USERS` to each tree:

```pycon
# main
200 405
# this PR
404 404
```

The search passes found the same 404 for a case-insensitive `WebSocketRoute` (the connection is refused), for a subclass that aliases a second path, and for the trailing-slash redirect (307 on main, 404 here). The only safeguard is the prose added at `docs/routing.md:279`, and nothing in the code checks it:

```markdown
A `Route`, `WebSocketRoute`, or `Mount` subclass may narrow matching or add
values to the child scope. It must not match paths outside its declared `path`.
```

The PR description makes this contract a deliberate choice, and I'm not disputing that. My objection is about where the knowledge lives. The next person who adds a route type, or a new way to match, has to update two places, and if they miss one the request just 404s.

> 🔧 **Fix:** Let each route class own the keys it can be indexed under. A route whose matching the router cannot prove narrower than its declared `path` (for example, a subclass that overrides `matches` or `path_regex`) should land in the fallback group, not be dropped. Plain `Route`, `WebSocketRoute` and `Mount` must keep the exact and prefix fast paths.

---

### 🟡 2 · The new routing index's ordering and rebuild behavior have no test that tells head from base

`starlette/_route_index.py`, `starlette/routing.py` and `tests/test_routing.py` change. One search pass copied this PR's tests onto the base code (the one without `_route_index.py`) and ran them: all three new tests and the edited websocket test pass there. They are also blind to these cases:

| Case | Input | Expected |
|---|---|---|
| The order of the exact and prefix groups when nothing is in the fallback group. The current test puts a catch-all `Host` first, so it only shows that the fallback group wins. | `Route("/resource/{name}")` registered before `Route("/resource/item")`, no `Host`, then `GET /resource/item` | the response body is `prefix`, because the first-registered route wins across groups |
| A subclass that breaks the documented contract | a `Route` subclass whose `path_regex` matches `/USERS` for the declared path `/users` | whatever the decision on #1 is gets pinned (fallback dispatch or an explicit refusal), not left to chance |
| A route added through the public API after the index is built | one request, then `router.add_route("/late", ...)`, then `GET /late` | 200 |

> 🔧 **Fix:** Each row gets a test that fails when the index's grouping or merge order is wrong. The existing routing tests must keep passing.

Out of scope, but worth a look:
- Static routes are now found by exact string lookup instead of a `$`-anchored regex, so a request for `/users%0A` now gets a 404 from `Route("/users")`. With a later `/{name}` route present, that request now goes to `/{name}` with `name == "users\n"`. Routes with parameters keep the old behavior.
- The rebuild check compares the list of routes, not their attributes, so a route whose `path` is changed in place after the first request is never re-indexed.
