## 🟡 Ship with care.

Nothing blocks the merge, but #1 quietly breaks `Route`/`Mount` subclasses that match paths other than their declared one, and #2's tests don't yet protect the new index. Both are worth fixing in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | Route subclasses that widen matching now return 404 with no error | `starlette/routing.py:679` |
| 2 | 🟡 DESIGN | The new tests also pass on `main` and don't cover the index's ordering or rebuild | `tests/test_routing.py` |

---

### 🟡 1 · Route subclasses that widen matching now return 404 with no error

`starlette/routing.py:679` · Anyone who subclasses `Route`, `WebSocketRoute` or `Mount` and overrides `matches()` or `path_regex` to accept other paths (case-insensitive routes, legacy aliases) now gets a 404. They get no error or warning at startup or at request time.

The new `Router._candidate_routes` decides which routes get asked by checking the concrete class and the declared `path`. It never consults the regex that `matches()` actually runs:

```python
                if isinstance(route, (Route, WebSocketRoute)):
                    if route.param_convertors:
                        route_index.add_prefix(index, route.path)
                    else:
                        route_index.add_exact(index, route.path)  # ← key comes from `path`, not from what matches() accepts
                elif isinstance(route, Mount):
                    route_index.add_prefix(index, route.path)
```

So the knowledge of "which paths can this route match" now lives in two places. One is the route's own `path_regex`/`matches()`. The other is this classification, plus `RouteIndex.add_prefix` parsing the string again with `"{" in segment`. Only the docs paragraph the diff adds at `docs/routing.md:279` keeps the two in agreement:

```markdown
A `Route`, `WebSocketRoute`, or `Mount` subclass may narrow matching or add
values to the child scope. It must not match paths outside its declared `path`.
Implement `BaseRoute` directly when you need independent path-matching behavior.
```

Here is the same subclass run against both trees. The script defines `CaseInsensitiveRoute(Route)`, which recompiles `self.path_regex` with `re.IGNORECASE`, and registers it as `Router([CaseInsensitiveRoute("/About", ...)])`:

```pycon
>>> TestClient(app).get("/about").status_code   # main
200
>>> TestClient(app).get("/about").status_code   # this PR
404
```

The finders saw the same 200 → 404 change for a param route (`/Users/{id}` hit as `/users/1`) and for a `matches()` override that maps an alias path. The decision itself is documented, but nothing in the code enforces it. A minor release silently stops matching these subclasses, and the only symptom users see is a 404.

> 🔧 **Fix:** a route whose matching can differ from its declared `path` must still be asked on every request, either by being detected and put in the fallback group or by the route publishing its own index key. Plain `Route`/`Mount` instances must keep using the exact and prefix groups.

---

### 🟡 2 · The new tests also pass on `main` and don't cover the index's ordering or rebuild

`starlette/routing.py` and `starlette/_route_index.py` change how routes are dispatched. The three new tests and the new `/ws` assertion all pass on `main` too (8 passed with head's test file run against base). The ordering test puts a `Host` first, which matches every path, so it still passed when the exact, prefix and fallback groups were joined in reverse with no `heapq.merge`. These cases have no test:

| Case | Input | Expected |
|---|---|---|
| A prefix route registered before an exact route for the same path | `Router([Route("/resource/{name}", → "prefix"), Route("/resource/item", → "exact")])`, GET `/resource/item` | body is `"prefix"` |
| A route with a dynamic first segment (fallback group) registered before an exact route | `Router([Route("/{x}", → "dyn"), Route("/a", → "a")])`, GET `/a` | body is `"dyn"` |
| A route added through the public API after the index was built | GET `/first`, then `router.add_route("/late", ...)`, then GET `/late` | status 200 |
| A static route hit with a trailing `%0A` | raw path `"/foo\n"` against `Route("/foo")`: 200 on `main` (the regex's `$` accepts a final newline), 404 now, while `/u/{id}` still accepts `/u/1\n` | the status this change intends, stated and pinned |
| The subclass contract from #1 | a `Route` subclass whose `matches()` accepts a path outside its `path` | whatever #1 decides, asserted |

> 🔧 **Fix:** each row needs a test that fails when the index is removed or its group order is changed, and the existing routing tests must keep passing.

---

Out of scope, but worth a look: the staleness check compares route objects by identity, so a route edited in place after the first request (`path`/`path_regex` rewritten) is dispatched with its old key. The description calls the snapshot "shallow", so this may be intended.
