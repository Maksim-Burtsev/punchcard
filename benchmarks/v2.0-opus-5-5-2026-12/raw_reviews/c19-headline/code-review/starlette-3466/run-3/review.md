6 findings (3 🔴 Important, 3 🟡 Nit):

1. 🔴 Important `starlette/routing.py:679`: Subclasses of Route, WebSocketRoute or Mount that override `matches()` to accept paths other than their declared `path` stop matching, and nothing warns about it. `_candidate_routes` puts every `isinstance(route, (Route, WebSocketRoute, Mount))` into the exact or prefix bucket based only on `route.path`, so the subclass's `matches()` never runs for other paths. This breaks existing code; the docs note does not prevent it. Fix: index only routes whose `matches` is the base-class implementation (for example `type(route).matches is Route.matches`) and send the rest to the fallback bucket.

   Failure scenario: A `CaseInsensitiveRoute(Route)` declared as `"/Items"` lowercases the path inside `matches()`. A request to `/items` finds no exact or prefix candidate, so `matches()` is never called and the response is 404 where it used to be 200. A Mount subclass that handles an alias prefix is skipped the same way.

2. 🔴 Important `starlette/routing.py:680`: Third-party Route or WebSocketRoute subclasses that don't call `super().__init__()` now crash the whole router with AttributeError. Indexing reads `route.param_convertors` and `route.path` on every Route instance, but such subclasses may never set those attributes because they only override `matches`/`handle`. Fix: use `getattr(route, "param_convertors", None)` and `getattr(route, "path", None)`, and fall back to `add_fallback` when either is missing.

   Failure scenario: `class MyRoute(Route): def __init__(self, ...): self.endpoint = ...` (no super call), with `matches` overridden. Before this change it routed correctly. Now the first request raises `AttributeError: 'MyRoute' object has no attribute 'param_convertors'`, so every request returns 500.

3. 🔴 Important `starlette/routing.py:674`: A Router subclass whose `__init__` does not call `Router.__init__` now crashes on every request. `_candidate_routes` reads `self._route_index`, which only `Router.__init__` sets. Fix: create it lazily, for example `getattr(self, "_route_index", None)`, or make it a class-level default.

   Failure scenario: A custom `class MyRouter(Router)` whose `__init__` sets `self.routes`, `self.default` and the other attributes by hand. Every request raises `AttributeError: _route_index`.

4. 🟡 Nit `starlette/_route_index.py:17`: The cache-staleness check only notices changes to the list itself, not changes to the route objects inside it. `is_stale` compares a snapshot of the list using identity/`__eq__`, so an index built from an old `route.path` or `param_convertors` stays in use after those attributes change. Fix: include each route's path and convertor-emptiness in the cache key, or document that routes must not be mutated in place.

   Failure scenario: Code sets `route.path, route.path_regex, route.path_format, route.param_convertors = "/new/{id}", *compile_path("/new/{id}")[...]` on an existing route. The route is still in the exact bucket under the old path, so `/new/1` returns 404 even though `route.matches()` would accept it.

5. 🟡 Nit `starlette/_route_index.py:17`: If `router.routes` is a tuple or another non-list sequence, the index is rebuilt on every request. `RouteIndex` stores `list(routes)`, and `list != tuple` is always True, so `is_stale` always returns True. Fix: compare against `list(routes)` or `tuple(routes)`, or store the original object and check identity plus length.

   Failure scenario: `router.routes = tuple(router.routes)` (or a custom Sequence). Every request rebuilds the whole index (O(N) allocations plus dict inserts) before matching, which defeats the optimization and adds overhead.

6. 🟡 Nit `starlette/_route_index.py:35`: Exact-path lookup uses string equality, but the route regex `^/foo$` with `re.match` also accepts `/foo\n`, because `$` matches just before a trailing newline. Requests whose path ends with a newline used to match parameterless routes and now get 404. Fix: if you want the new behavior, keep it and add a test; otherwise also look up `path.removesuffix("\n")`. The cleaner option is to switch compile_path to `\Z` / `fullmatch` so the two code paths agree.

   Failure scenario: A request to `/foo%0A` (decoded path `/foo\n`) used to reach `Route("/foo")` and now returns 404. A parameterized route such as `/users/{id}` still accepts the trailing newline, so the two kinds of route are now inconsistent.
