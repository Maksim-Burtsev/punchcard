## 🟡 Ship with care.

This can merge, but before it ships I'd close #1 and #2, which are both silent changes to which route handles a request, and add the missing tests in #3.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The router decides which routes can be indexed by their class, so a `Route` or `Mount` subclass that matches more widely now returns 404 with no warning | `starlette/routing.py:678` |
| 2 | 🟡 DESIGN | The exact-path index is a second copy of the matching rule, and it disagrees with the route's regex | `starlette/_route_index.py:19` |
| 3 | 🟡 DESIGN | The new candidate ordering and redirect paths have no test that can fail | `tests/test_routing.py` |

---

### 🟡 1 · The router decides which routes can be indexed by their class, so a `Route` or `Mount` subclass that matches more widely now returns 404 with no warning

`starlette/routing.py:678` · Apps that subclass `Route` or `Mount` and override `matches()` or `path_regex` stop receiving requests outside the declared `path`, and nothing tells them.

`_candidate_routes` decides whether a route can be indexed from its concrete class, then trusts the route's declared `path`:

```python
            for index, route in enumerate(routes):
                if isinstance(route, (Route, WebSocketRoute)):  # ← any subclass, whatever its matches() does
                    if route.param_convertors:
                        route_index.add_prefix(index, route.path)
                    else:
                        route_index.add_exact(index, route.path)
                elif isinstance(route, Mount):
                    route_index.add_prefix(index, route.path)
```

The only place that guarantees a subclass stays inside its `path` is the new prose at `docs/routing.md:279`:

```markdown
A `Route`, `WebSocketRoute`, or `Mount` subclass may narrow matching or add
values to the child scope. It must not match paths outside its declared `path`.
```

I ran the same app against both trees. It has one case-insensitive subclass, `CIRoute("/users", ..., methods=["GET"])`, whose `matches()` lowercases `scope["path"]` and then calls `super()`:

```text
# main
GET /Users -> 200
POST /Users -> 405
# this PR
GET /Users -> 404
POST /Users -> 404
```

The finders saw the same thing in other cases:
- A `Mount` that rewrites `/v1/api/...` returns 404 on head.
- A `Route` that widens its regex to accept `/items.json` returns 404 on head.
- A route that also accepts the path without a trailing slash used to return 200. On head it returns a 307 redirect when `redirect_slashes` is on, and 404 when it is off.

The restriction itself is a deliberate choice, and the docs say so. The problem is that it lives only in the docs. Nothing in the code enforces it, so apps that break it get 404s instead of an error or a fallback to the old behavior.

> 🔧 **Fix:** Whether a route can be indexed should be stated by the route itself (or checked against it), not guessed from its class. A subclass that overrides `matches()` or `path_regex` should be treated as a fallback candidate or rejected loudly. Plain `Route`, `WebSocketRoute` and `Mount` should still be indexed.

---

### 🟡 2 · The exact-path index is a second copy of the matching rule, and it disagrees with the route's regex

`starlette/_route_index.py:19` · A request that the exact route used to handle now goes to a later parameter route, or gets a 404.

Routes without parameters are now found by comparing the request path as a plain string:

```python
    def add_exact(self, index: int, path: str) -> None:
        self._exact.setdefault(path, []).append(index)
```

`Route.matches` still decides with the regex that `compile_path` builds, which ends in `re.escape(path[idx:]) + "$"`. In Python, `$` also matches just before a final `\n`. So the dictionary lookup and the regex disagree, and the route that wins changes. I ran this against both trees with `Router([Route("/admin", ...), Route("/{page}", ...)])`:

```text
# main
GET /admin%0A -> admin
# this PR
GET /admin%0A -> page='admin\n'
```

A path containing a newline is an edge case. The cause is not: the index re-implements in `_route_index.py` part of the path rules that `compile_path` owns, so every future change to those rules has to be made twice.

> 🔧 **Fix:** For any request path, the set of candidates the index returns must include every route whose `matches()` would accept that path. Derive the index keys from the same compiled rule the route uses, and add a test for the `/admin%0A` case.

---

### 🟡 3 · The new candidate ordering and redirect paths have no test that can fail

`starlette/_route_index.py` and `starlette/routing.py` change, but the added tests would stay green under realistic bugs in the new code. Pass 3 checked this with mutant worktrees: a version that puts the fallback group first still passes `test_router_preserves_order_across_index_groups`. That test has every route as a candidate, so the shortcut `len(candidates) == len(routes)` returns `iter(routes)` and hides the order in which groups are merged. A version that looks up redirect candidates with the original `scope` still passes `test_mount_urls`.

| Case | Input | Expected |
|---|---|---|
| A prefix route registered before an exact route, with a non-candidate present so the shortcut can't fire | `[Route("/resource/{name}"), Route("/resource/item"), Route("/zzz")]`, GET `/resource/item` | The `{name}` route handles it |
| 405 when the exact and prefix groups interleave | `[Route("/x/{id}", methods=["POST"]), Route("/x/1", methods=["PUT"]), Route("/zzz")]`, GET `/x/1` | 405 with `allow: POST` |
| A trailing-slash redirect to an exact route | `Router([Route("/about/")])`, GET `/about`, no redirect follow | 307 to `http://testserver/about/` |
| A direct `BaseRoute` subclass that matches outside any declared path | A `BaseRoute` that also accepts `/alias`, GET `/alias` | It still handles the request, which shows the fallback group is consulted |

> 🔧 **Fix:** Each row should have a test that fails when the matching part of the index is broken or reverted. The existing routing tests should keep passing.

---

Two smaller points are outside these findings and need no change now:
- Editing a route's `path` in place after the first request doesn't rebuild the index, so that route becomes unreachable at both paths. Nothing in Starlette does this.
- If `router.routes` is reassigned to a tuple, the index is rebuilt on every request (a finder measured about 297 µs per request with 2,000 routes).
