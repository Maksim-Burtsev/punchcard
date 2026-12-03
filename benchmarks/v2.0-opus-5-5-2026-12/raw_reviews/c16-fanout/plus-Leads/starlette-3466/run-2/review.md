## 🟡 Ship with care.

Nothing here blocks the merge. #1 is a question about the subclass contract you documented, and #2 and #3 should ideally be closed in this PR.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔵 QUESTION | Existing Route subclasses that match more than their declared path now 404 with no warning | `starlette/routing.py:678` |
| 2 | 🟡 DESIGN | The index keeps a second copy of Route's matching rule, and the two copies already disagree | `starlette/_route_index.py:32` |
| 3 | 🟡 DESIGN | The ordering guarantee of the index has no test that can fail | `starlette/_route_index.py`, `tests/test_routing.py` |

---

### 🔵 1 · Existing Route subclasses that match more than their declared path now 404 with no warning

`starlette/routing.py:678` · Users whose `Route`/`Mount` subclass widens matching (case-insensitive, trailing-slash-tolerant) get 404s after upgrading, and nothing tells them why.

`_candidate_routes` files every `Route`, `WebSocketRoute` and `Mount` by `route.path`. It does not check whether the subclass overrides `matches()` or `path_regex`:

```python
            for index, route in enumerate(routes):
                if isinstance(route, (Route, WebSocketRoute)):
                    if route.param_convertors:
                        route_index.add_prefix(index, route.path)
                    else:
                        route_index.add_exact(index, route.path)   # ← subclass's own matches() is never asked about other paths
```

The new rule exists only as a sentence in `docs/routing.md:279`:

```markdown
A `Route`, `WebSocketRoute`, or `Mount` subclass may narrow matching or add
values to the child scope. It must not match paths outside its declared `path`.
```

I ran `Router([CaseInsensitiveRoute("/about", ok)])` on both trees. `CaseInsensitiveRoute` is a `Route` subclass that only recompiles its `path_regex` with `re.IGNORECASE`:

```pycon
# main
CaseInsensitiveRoute GET /About -> 200
# this PR
CaseInsensitiveRoute GET /About -> 404
```

The PR description makes this choice deliberately. What it doesn't cover is how the change lands for users. Before this change, overriding `matches()` was a working public extension point. With this PR it becomes a rule that only the docs state, with no deprecation, no warning and no runtime check, and the only symptom is a 404 in production. Would you consider indexing only routes whose `matches`/`path_regex` are Starlette's own, and keeping any route that overrides them as a candidate for every path? That would keep the speedup for ordinary routes and keep existing subclasses working.

> 🔧 **Fix:** a subclass that overrides matching is either still offered every path, or fails loudly when the router builds its index. Ordinary `Route`/`Mount` instances and FastAPI-style subclasses that only annotate the scope stay indexed.

---

### 🟡 2 · The index keeps a second copy of Route's matching rule, and the two copies already disagree

`starlette/_route_index.py:32` · For static routes, the router now decides "does this path match?" with a dict lookup, while `Route.matches` still decides it with the regex from `compile_path`. Any future change to one of them silently breaks the other.

`RouteIndex.match` answers by string equality on the exact path:

```python
    def match(self, path: str) -> Iterable[int]:
        groups: list[list[int]] = []
        exact = self._exact.get(path)   # ← equality: one rule
```

`compile_path` at `starlette/routing.py:160` builds the regex the route itself uses:

```python
        path_regex += re.escape(path[idx:]) + "$"   # ← regex `$`: another rule (also matches before a trailing "\n")
```

The two already give different answers. In a router with `Route("/users")` and `Route("/users/{id}")`, static routes now refuse a trailing `%0A` while parameterised routes still accept it:

```pycon
# main
GET /users%0A   -> 200
GET /users/1%0A -> 200
# this PR
GET /users%0A   -> 404
GET /users/1%0A -> 200
```

Being stricter here is harmless in itself. The real problem is the second copy of the rule: any later option on `Route` or `compile_path` (case folding, optional trailing slash, a new convertor syntax that the index's `"{" in segment` check doesn't recognise) has to be mirrored in `RouteIndex`, or those routes become unreachable without any error.

> 🔧 **Fix:** the route that owns the matching rule also says which paths it can match, so the index never re-derives it from `route.path`. Static and dynamic routes must give the same answer for the same quirk.

---

### 🟡 3 · The ordering guarantee of the index has no test that can fail

`starlette/_route_index.py` and `tests/test_routing.py` · The PR's central claim is that `heapq.merge` keeps first-registered-wins across the exact, prefix and fallback groups. One finder replaced the merge with plain concatenation (exact, then prefix, then fallback) and ran the new tests plus `test_router_add_websocket_route`: `8 passed`. Only the older `test_router` (fallback before exact) failed. In `test_router_preserves_order_across_index_groups`, all three routes are candidates, so the `len(candidates) == len(routes)` shortcut iterates `routes` directly, and the `Host` matches every path anyway. The test never compares exact order with prefix order.

| Case | Input | Expected |
|---|---|---|
| prefix registered before exact, with no catch-all in front | `[Route("/resource/{n}"), Route("/resource/item"), Route("/other")]`, GET `/resource/item` | the `{n}` route wins |
| Mount registered before a static route under it | `[Mount("/m", app), Route("/m/x")]`, GET `/m/x` | the mount wins |
| a fallback-group mount between prefix and exact | `[Route("/r/{n}"), Mount("/{t}", app), Route("/r/x")]`, GET `/r/x` | the `{n}` route wins |
| redirect_slashes where the redirected path falls in a different group | `[Route("/u/{n}/")]`, GET `/u/1`; `[Route("/a/")]`, GET `/a` | 307 to the slash-terminated URL |
| the documented subclass boundary | a `Route` subclass whose `matches` accepts a path outside its declared `path` | the behaviour chosen in #1, pinned |

> 🔧 **Fix:** each row has a test that goes red when the merge is replaced by concatenation or when the groups are reordered. The new rebuild and subclass tests keep passing.

---

All five pre-render checks passed, and the scratch worktrees are removed. Your repo has only its original worktree.
