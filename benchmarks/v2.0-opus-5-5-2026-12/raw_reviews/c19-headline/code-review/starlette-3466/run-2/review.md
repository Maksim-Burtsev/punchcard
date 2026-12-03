I found 4 issues: 2 important and 2 nits. Nothing was verified by running it.

4 findings (2 🔴 Important, 2 🟡 Nit):

1. 🔴 Important `starlette/routing.py:678`: Subclasses of `Route`, `WebSocketRoute` or `Mount` that match paths their declared `self.path` doesn't cover now silently return 404. `_candidate_routes` files these routes in the index by `route.path` (exact or first segment). Before this change, every route's `matches()` ran on every request. This breaks subclasses that override `matches()` or `path_regex` (case-insensitive routes, regex routes, legacy aliases), and the only notice is a docs paragraph. Fix: index only exact `Route`, `WebSocketRoute` and `Mount` classes, or subclasses that don't override `matches`/`path_regex`, and send other subclasses to the fallback group. Alternatively, add a class-level opt-in flag.

   Failure scenario: `class CIRoute(Route): def matches(self, scope): scope = {**scope, 'path': scope['path'].lower()}; return super().matches(scope)` declared with `Router([CIRoute('/users', ...)])`. Before, GET /USERS returned 200. Now `index.match('/USERS')` finds no exact entry for '/USERS', so the route is never tried and the response is 404.

2. 🔴 Important `starlette/routing.py:676`: A `Router` subclass whose `__init__` doesn't call `super().__init__` (or a Router restored from a pickle made before this change) now raises `AttributeError` on every request. `_candidate_routes` reads `self._route_index`, which only `Router.__init__` sets. Before, `app()` only needed `self.routes`. Fix: create the index lazily, e.g. `getattr(self, '_route_index', None)`, and build it when it is missing.

   Failure scenario: `class MyRouter(Router): def __init__(self, routes): self.routes = routes; self.redirect_slashes = True; self.default = self.not_found; ...`. Before, requests were routed normally. Now every HTTP or WebSocket request fails with `AttributeError: 'MyRouter' object has no attribute '_route_index'`.

3. 🟡 Nit `starlette/_route_index.py:17`: Changing a route in place (its `path`, `path_regex` or `param_convertors`) isn't detected, so requests go to stale index entries. `is_stale` compares the stored list with `routes` using `==`. Python's list compare treats the same object as equal to itself, so a mutated route still looks unchanged. Fix: document that routes must not be changed in place, or store `(type, path, bool(param_convertors))` per route and compare that.

   Failure scenario: `r = Route('/old', ep)`; `router.routes = [r]`; serve one request; then `r.path = '/new'` and `r.path_regex, r.path_format, r.param_convertors = compile_path('/new')`. GET /new returns 404 because the index still files the route under '/old'.

4. 🟡 Nit `starlette/_route_index.py:17`: If `routes` is not a list, the index is rebuilt in full on every request, and twice when the request takes the redirect-slashes path. `is_stale` compares a stored `list` with the live `routes` object, and a list never equals a tuple or other sequence, so it always reports stale. Fix: store `self._routes` with the same type as the input, or compare with `len(...)` plus `all(a is b ...)` element by element.

   Failure scenario: `router.routes = tuple(routes)` with 500 routes: every request re-runs `RouteIndex` construction over all 500 routes. That is a hidden slowdown on the code path this change set out to make faster.

I found no CLAUDE.md files in the repository.
