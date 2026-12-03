I reviewed `9c594b56..HEAD` and found three issues. The first is a real compatibility break; the other two are smaller. I checked all three with a small script against both the base commit and HEAD, without running the test suite.

1. **Routes that match more than their declared path stop working (important).** The new lookup decides which routes to try from the route's `path` string, not from its `path_regex`. So a route whose regex matches more than its declared path is never tried for those extra paths. Two common examples:
   - A route changed to accept an optional trailing slash (`^/foo/?$`): `GET /foo/` went from 200 to 404.
   - A `Route` subclass that matches case-insensitively, declared as `/Bar`: `GET /bar` went from 200 to 404.

   The new docs paragraph describes the rule but doesn't enforce it, and nothing warns when a route breaks it. This needs either a release note calling it a breaking change, or a way for these routes to opt out of the shortcut.

2. **`Router` subclasses that skip `super().__init__()` now crash (nit).** The lookup expects an attribute that only `Router.__init__` creates. Such a subclass now raises `AttributeError` on every request; at the base commit the same request returned 200. Creating the attribute on first use would fix it.

3. **Paths ending in a newline no longer match (nit).** A request like `/foo%0A` used to reach `Route("/foo")`, because the regex `$` also matches before a trailing newline. It now gets 404. That's arguably better, but it isn't mentioned anywhere.

The rest of the logic holds up:
- **Route order:** the three route groups never overlap and each stays in registration order, so the first registered match still wins.
- **Other paths:** redirect-slash handling, `Host` routes and root mounts all still behave the same.
- **Route changes:** the copied route list correctly rebuilds the index after the list is edited.
