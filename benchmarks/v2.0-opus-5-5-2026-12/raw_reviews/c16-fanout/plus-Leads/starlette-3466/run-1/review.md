## 🟡 Ship with care.

Nothing here blocks the merge, but #1 silently changes how existing `Route`/`Mount` subclasses dispatch. Settle it before release, and add the tests in #2 in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The router now picks candidates by `route.path` while routes still match by `path_regex`, so subclasses that differ are silently skipped | `starlette/routing.py:679` |
| 2 | 🟡 DESIGN | The new index's ordering and redirect paths have no test that fails when they break | `starlette/routing.py`, `starlette/_route_index.py` |

---

### 🟡 1 · The router now picks candidates by `route.path` while routes still match by `path_regex`, so subclasses that differ are silently skipped

`starlette/routing.py:679` · Any `Route`, `WebSocketRoute` or `Mount` subclass whose matching accepts more than its literal `path` stops being reached. This covers case-insensitive or optional-trailing-slash routes, which are a common extension in third-party code. The request falls through to a later route's 405, a redirect, or a 404, and nothing reports an error.

The diff makes `Router._candidate_routes` decide which routes a request may reach, using each route's concrete type and its declared `path`:

```python
if isinstance(route, (Route, WebSocketRoute)):
    if route.param_convertors:
        route_index.add_prefix(index, route.path)
    else:
        route_index.add_exact(index, route.path)      # ← keyed on the literal string
elif isinstance(route, Mount):
    route_index.add_prefix(index, route.path)
else:
    route_index.add_fallback(index)
```

The route itself still decides by its compiled regex, in `Route.matches` at `starlette/routing.py:247`. A subclass can legitimately replace that regex, or override `matches`:

```python
match = self.path_regex.match(route_path)
```

Rule: "what can this route match" now has two owners. In the setup below, `CaseInsensitiveRoute` is a `Route` subclass that recompiles `path_regex` with `re.IGNORECASE`. The router holds `[CaseInsensitiveRoute("/Users", ok), Route("/{x}", ok, methods=["POST"])]`, and the client requests `GET /users`:

```pycon
# main
>>> r = client.get("/users"); (r.status_code, r.headers.get("allow"))
(200, None)
# this PR
>>> r = client.get("/users"); (r.status_code, r.headers.get("allow"))
(405, 'POST')
```

The finders reproduced the same pattern for an optional-slash subclass (404, or an extra 307 when `redirect_slashes=True`), for a case-insensitive `Mount` (404), and for the `redirect_slashes` probe (307 → 404). The same cache also goes stale when a route's `path` is reassigned in place after the first request, because `is_stale` compares a shallow list and the route objects are identical. The new docs paragraph states the contract, but nothing enforces it, so a library that relies on the old behavior learns about it only from production 404s.

> 🔧 **Fix:** Make "which paths can this route match" a single fact that the route owns. The index should then either use the route's own declaration or treat any route whose matching it can't vouch for as a fallback candidate. Plain `Route`/`WebSocketRoute`/`Mount` instances should keep their exact and prefix indexing and their current benchmarks.

---

### 🟡 2 · The new index's ordering and redirect paths have no test that fails when they break

`starlette/routing.py` and `starlette/_route_index.py` change. The new tests' bodies pass unchanged on the old linear scan. Mutation runs showed that a broken group merge and a wrong redirect lookup each survive the existing tests on these inputs:

| Case | Input | Expected |
|---|---|---|
| prefix group registered before an exact route, no fallback route present | `[Route("/resource/{name}"), Route("/resource/item")]`, `GET /resource/item` | the `{name}` route answers; concatenating exact before prefix must go red |
| redirect probe reaching an exact route whose key differs from the request | `[Route("/x/")]`, `GET /x` | 307 to `/x/`; looking up the original path instead of `redirect_scope` must go red |
| Mount with a parameter in its first segment is dispatched, not only reversed | `[Mount("/{tenant}", routes=[Route("/a", ...)])]`, `GET /t1/a` | 200 with `tenant == "t1"` |

> 🔧 **Fix:** Add a test for each row that fails against a deliberately broken index (concatenated groups, wrong redirect key, Mount indexed as exact). The three new tests must keep passing.

---

Out of scope, but worth knowing:
- Static routes no longer match a path with a trailing `\n` (`/users%0A`). The old `$`-anchored regex accepted it, and dynamic routes still do.
- A `Router` subclass that skips `super().__init__` now raises `AttributeError: _route_index` on every request.
- Assigning a tuple to `router.routes` makes the index rebuild on every request.
