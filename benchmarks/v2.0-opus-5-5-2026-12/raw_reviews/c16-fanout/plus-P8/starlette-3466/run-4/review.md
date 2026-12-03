## 🟡 Ship with care.

Nothing here blocks the merge. #1 is a small dispatch change the PR doesn't mention, and #2 is a missing test for the new ordering guarantee. Both are worth fixing in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The exact-path index and the route regex disagree, so plain `Route`s now dispatch differently | `starlette/routing.py:678` |
| 2 | 🟡 DESIGN | The cross-group ordering guarantee is only tested with the fallback route first | `tests/test_routing.py` |

---

### 🟡 1 · The exact-path index and the route regex disagree, so plain `Route`s now dispatch differently

`starlette/routing.py:678` · This hits unmodified `Route`s with no parameters, not only the subclasses the new docs warn about: a request that used to reach them now gets a 404 or goes to a later route.

The index decides from `route.path` which routes `matches()` gets called for. A route without parameters is only found when the request path equals `route.path` exactly:

```python
for index, route in enumerate(routes):
    if isinstance(route, (Route, WebSocketRoute)):
        if route.param_convertors:
            route_index.add_prefix(index, route.path)
        else:
            route_index.add_exact(index, route.path)   # ← string equality decides who gets a chance
```

`matches()` uses a different test: the regex that `compile_path` builds at `starlette/routing.py:161`. Its `$` also matches just before a trailing newline, so `^/foo$` accepts `/foo\n`:

```python
        path_regex += re.escape(path[idx:]) + "$"
```

So a decoded `%0A` at the end of the path now skips the exact route, and a later catch-all wins. Both runs below use `Router([Route("/foo", PlainTextResponse("foo")), Route("/{x}", PlainTextResponse("param"))])`, requested through `TestClient` with `GET /foo%0A`:

```pycon
# main
200 foo
# this PR
200 param
```

The same input without the catch-all gives 200 on main and 404 on this PR. A parametrised route such as `/users/{id}` still accepts the newline, because its candidacy is decided by prefix and the regex then does the matching. The result is inconsistent behaviour between the two route kinds in a change that claims to preserve dispatch.

> 🔧 **Fix:** a path that goes into the exact group must accept exactly the request paths the route's own regex accepts. That can be done by tightening the regex or by widening the lookup, as long as exact and parametrised routes treat a trailing newline the same way. Add a test that pins that behaviour; first-registered-wins must keep holding for every request the regex accepts.

---

### 🟡 2 · The cross-group ordering guarantee is only tested with the fallback route first

`tests/test_routing.py` is the only test of the `heapq.merge` ordering in `starlette/_route_index.py`. That test puts the `Host` fallback at index 0, so it can't tell registration order apart from "fallback group first". No test reaches this case:

| Case | Input | Expected |
|---|---|---|
| a fallback route registered between a prefix route and an exact route, with all three matching | `[Route("/resource/{name}"), Host("testserver", ...), Route("/resource/item")]`, `GET /resource/item` | the prefix route (index 0) answers, not the `Host` and not the exact route |

> 🔧 **Fix:** add a test where the fallback route is neither first nor last. It must go red if the groups are concatenated in any fixed order instead of merged by registration index; the existing order test should keep passing.

---

These were already decided, so I didn't raise them. The PR description and the new `docs/routing.md` paragraph make the declared-path contract deliberate. The runs confirmed its expected cost: `Route` subclasses with case-insensitive or replaced regexes, alias paths, or `matches()` that reads the full `scope["path"]` now get 404 silently. A subclass that never sets `param_convertors` now raises `AttributeError` on every request to that router. Mutating a route's `path` in place after the first request is not detected by the shallow-snapshot staleness check.
