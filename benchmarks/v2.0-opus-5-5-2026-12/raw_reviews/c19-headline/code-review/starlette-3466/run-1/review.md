No CLAUDE.md files govern this repo, so the conventions angle found nothing. I found no misrouting for the standard `Route`, `WebSocketRoute`, `Mount` and `Host` classes. The findings below concern subclasses, the stale-index check, and performance.

7 findings (5 🔴 Important, 2 🟡 Nit):

1. 🔴 Important `starlette/routing.py:679`: Existing `Route`, `WebSocketRoute` and `Mount` subclasses that override `matches()` or `path_regex` to match paths other than their literal `path` now silently return 404. This covers case-insensitive or trailing-slash-tolerant routes. `_candidate_routes` files each route under its declared `route.path` (exact key or first segment) and never calls `matches()` for routes outside that bucket. Fix: index only routes whose `type(route).matches` and `path_regex` are the stock ones and treat everything else as fallback, or ship this as a documented breaking change with a deprecation path instead of only a docs note.

   Failure scenario: A user has `class CIRoute(Route)` whose `path_regex = re.compile('^/users$', re.I)`. Before this change, `GET /USERS` returned 200. Now `_exact['/users']` doesn't match '/USERS' and the route is never tried, so the request gets a 404.

2. 🔴 Important `starlette/routing.py:680`: Every request now fails with AttributeError if a `Route` or `WebSocketRoute` subclass has no `param_convertors` attribute. This happens when the subclass overrides `__init__`/`matches` without calling `Route.__init__`. The index build reads `route.param_convertors` and `route.path` unconditionally, while the old loop only called `route.matches()`. Fix: read them with `getattr(route, 'param_convertors', None)` / `getattr(route, 'path', None)` and send the route to the fallback group when they are missing.

   Failure scenario: `class MyRoute(Route): def __init__(self, ...): self.endpoint = ...` with a custom `matches()` and no `param_convertors` attribute. The first request raises `AttributeError` in `_candidate_routes`, so the whole app returns 500.

3. 🔴 Important `starlette/routing.py:676`: `Router` subclasses that don't call `Router.__init__` now crash on every request. `self._route_index` is only set in `Router.__init__`, and `_candidate_routes` reads it unconditionally. Before this change, such subclasses only needed `routes`, `redirect_slashes`, `default` and similar attributes. Fix: create the index lazily, for example with `getattr(self, '_route_index', None)`, or make it a class-level default `RouteIndex()`.

   Failure scenario: `class MyRouter(Router): def __init__(self, routes): self.routes = routes; self.redirect_slashes = True; self.default = self.not_found; self.middleware_stack = self.app`. Each request now raises `AttributeError: 'MyRouter' object has no attribute '_route_index'`.

4. 🔴 Important `starlette/_route_index.py:17`: `is_stale` compares the routes by value (`list !=`), so a route mutated in place is never detected. Changing `route.path`/`path_regex`/`param_convertors` on an object already in `router.routes` (as prefixing/include helpers do) keeps the old index bucket. The index keeps the snapshot of the same objects, and those always compare equal to themselves. Fix: key staleness on something that captures per-route path state, such as a tuple of `(id(route), route.path)`, or document that `route.path` must not change after the first request.

   Failure scenario: The router serves one request. Then `r = router.routes[0]; r.path = '/v2/items'; r.path_regex, r.path_format, r.param_convertors = compile_path('/v2/items')`. `GET /v2/items` returns 404, because the index still files r under the exact key '/items'.

5. 🔴 Important `starlette/_route_index.py:17`: After routes are swapped for equal but different objects, every request deep-compares the whole route tree. `is_stale` uses `__eq__`, and since the lists compare equal the stored `_routes` snapshot is never refreshed. From then on each request calls `Route.__eq__`/`Mount.__eq__`, which recurses through `Router.__eq__` over every nested route. That cancels the speedup the index is meant to give and grows with total app size. A non-list `routes` (for example a tuple) never compares equal, so the index is rebuilt on every request. Fix: compare by identity (store the list object plus its length/version, or compare element ids) and refresh `_routes` after a successful check.

   Failure scenario: A hot-reload step does `router.routes = [Mount('/api', routes=build_routes())]`, producing an equal tree. Every request after that recursively compares both full route trees. Or `router.routes = tuple(...)` causes a full index rebuild on every request.

6. 🟡 Nit `starlette/_route_index.py:12`: `RouteIndex` holds a copy of the routes list for as long as the index lives. Superseded routes and the apps they reference are therefore kept in memory until the next rebuild. This is a minor leak or lifetime extension caused by the staleness snapshot. Fix: store ids or a cheap version token instead of the route objects.

   Failure scenario: Routes are replaced dynamically (plugin unload), but no request has triggered a rebuild yet. The old endpoints, mounted apps and their state stay referenced through `router._route_index._routes`.

7. 🟡 Nit `starlette/_route_index.py:8`: The docstring "Find route candidates in O(N) worst-case time" misdescribes the class. The work it adds per request is the `is_stale` list comparison plus a merge over the fallback group, and the point of the index is fewer than N candidates in the common case. Fix: reword the docstring to say what it does: an exact-path and first-segment index with order-preserving fallback.

   Failure scenario: A maintainer reading the docstring assumes no speedup, or a linear-only cost. The behavior itself is not affected.
