## 🟡 Ship with care.

Nothing here blocks the merge. One change is worth making in this same PR. The route index decides which routes are tried for a request, but it works that out from `route.path` alone, while `matches()` still decides whether a route matches. When the two disagree, the request quietly gets a 404 or a redirect it didn't get before.

---

### 🟡 1 · The index works from `route.path`, so subclassed or edited routes now get 404s with no warning

`starlette/routing.py:678` · Some apps subclass Route or Mount and change how it matches, or edit a route after the app has started. Those requests worked before this change and now return 404, or a 307 redirect, with nothing raised or logged.

The diff builds the index in `Router._candidate_routes`. It sorts each route into a group using only `route.path` and `param_convertors`, and never looks at `path_regex` or `matches()`:

```python
            for index, route in enumerate(routes):
                if isinstance(route, (Route, WebSocketRoute)):
                    if route.param_convertors:
                        route_index.add_prefix(index, route.path)  # ← decided by the declared path
                    else:
                        route_index.add_exact(index, route.path)  # ← never asks path_regex / matches()
                elif isinstance(route, Mount):
                    route_index.add_prefix(index, route.path)
                else:
                    route_index.add_fallback(index)
```

The index is only rebuilt when the list of routes changes, not when a route in it changes. This check is at `starlette/_route_index.py:16`:

```python
    def is_stale(self, routes: Sequence[object]) -> bool:
        return self._routes != routes  # ← identity-first list compare; edits to a route's path/regex go unseen
```

I ran the same script against both trees. The first case is a `Route` subclass (`TolerantRoute("/items", ok, methods=["POST"])`) whose `path_regex` also accepts a trailing slash and any letter case. The second is a plain `Route("/a")` whose `path` and `path_regex` were changed to `/b` after the first request:

```pycon
# main
POST /ITEMS -> 200
POST /items/ -> 200
in-place edit, GET /b -> 200
# this PR
POST /ITEMS -> 404
POST /items/ -> 307
in-place edit, GET /b -> 404
```

The 307 comes from the redirect_slashes check, which goes through the same index. A client that changes the method on a redirect, or doesn't follow it, never reaches the handler. The new rule in `docs/routing.md:279` covers subclasses, but nothing enforces it at runtime, and it doesn't cover routes edited after startup. Starlette is a published package with subclasses outside this repository, and this is an unversioned change to what those subclasses could rely on. The new `test_route_subclass_uses_declared_path` only requests the declared path, so it passes with or without the index.

> 🔧 **Fix:** A route whose matching the index can't infer from its declared path must either still be tried for every path, or fail loudly instead of returning a silent 404. Routes that keep the stock matching must stay indexed. Add a test that pins whichever rule you choose.

Out of scope, but look at this: a path ending in a newline (`/foo%0A`) used to match a parameter-less route through Python's `$`, and now returns 404. That's arguably a fix, but it changes behaviour without a changelog entry.
