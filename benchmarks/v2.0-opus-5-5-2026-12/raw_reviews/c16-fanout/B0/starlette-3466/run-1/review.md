## 🟡 Ship with care.

Nothing here blocks the merge. #1 changes behaviour for existing `Route`/`Mount` subclasses in a published package, so the maintainers should decide on it before release. #2 and #3 are ways the index can disagree with the routes it summarises, and #4 lists the cases the new tests don't cover.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | Existing Route/Mount subclasses that match beyond their declared path now silently return 404 | `starlette/routing.py:679` |
| 2 | 🟡 DESIGN | The exact-path index is a second copy of the matching rule, and the two already disagree | `starlette/_route_index.py:34` |
| 3 | 🟡 DESIGN | The cache check compares routes with `__eq__`, not the fields the index is built from | `starlette/_route_index.py:16` |
| 4 | 🟡 DESIGN | The index's ordering, redirect and rebuild branches lack tests | `starlette/_route_index.py`, `starlette/routing.py` |

---

### 🟡 1 · Existing Route/Mount subclasses that match beyond their declared path now silently return 404

`starlette/routing.py:679` · Apps built on a `Route` or `Mount` subclass that matches differently from its `path` (aliases, case-insensitive routes, a custom `path_regex`) start returning 404 after upgrading, with no warning or error.

The new `_candidate_routes` places a route in the index based only on its type and its declared `path`:

```python
if isinstance(route, (Route, WebSocketRoute)):
    if route.param_convertors:
        route_index.add_prefix(index, route.path)
    else:
        route_index.add_exact(index, route.path)   # ← route.matches() is never consulted
elif isinstance(route, Mount):
    route_index.add_prefix(index, route.path)
```

The only place the new rule is stated is the paragraph the diff adds at `docs/routing.md:279`:

```markdown
A `Route`, `WebSocketRoute`, or `Mount` subclass may narrow matching or add
values to the child scope. It must not match paths outside its declared `path`.
```

I ran a probe in both trees. It uses `CIRoute("/Foo")`, a `Route` subclass that recompiles its `path_regex` with `re.I`, and requests `/foo`:

```text
# main
P3b case-insens: GET '/foo' -> 200 'ci'
# this PR
P3b case-insens: GET '/foo' -> 404 'Not Found'
```

The finders reproduced the same 200 → 404 change for three more subclasses:
- a subclass that overrides `matches()` to serve a legacy alias;
- a `Mount` subclass that uses `re.I`;
- a subclass that returns `PARTIAL`, where the response went from 405 to 404.

Narrowing the subclass contract is a decision the authors made deliberately. What this card raises is how the change lands. Starlette's users live outside this build, and on an upgrade the narrower contract shows up only as wrong 404s.

> 🔧 **Fix:** A subclass whose matching can differ from its declared `path` should either stay a candidate for every path or fail loudly when it is registered, so it does not silently drop out of routing. Plain `Route`, `WebSocketRoute` and `Mount` instances keep the indexed fast path.

---

### 🟡 2 · The exact-path index is a second copy of the matching rule, and the two already disagree

`starlette/_route_index.py:34` · A static `Route` now answers some requests differently than its own `path_regex` would, and the next change to `compile_path` has to be repeated in the index by hand.

The index looks up a static route by plain string equality on the request path:

```python
exact = self._exact.get(path)
if exact is not None:
    groups.append(exact)
```

`compile_path` at `starlette/routing.py:161` still defines matching with a regex anchored by `$`. In Python, `$` also matches just before a trailing newline:

```python
path_regex += re.escape(path[idx:]) + "$"
```

I ran a probe in both trees with `Router([Route("/foo", ...)])` and requested `/foo%0A`:

```text
# main
P1 newline: GET '/foo%0A' -> 200 'foo'
# this PR
P1 newline: GET '/foo%0A' -> 404 'Not Found'
```

Routes with parameters still go through the regex and return 200 for the same kind of request. So in this PR, how a route matches depends on whether it has a convertor, and the PR description presents the change as performance-only.

> 🔧 **Fix:** Matching should be defined in one place, and the index must only narrow the candidates to routes that the same rule would accept. Every route kind should give the same answer with and without the index.

---

### 🟡 3 · The cache check compares routes with `__eq__`, not the fields the index is built from

`starlette/_route_index.py:16` · If a route object already in the list has its path changed after the first request, the index stays stale and the new path returns 404.

The staleness check compares the snapshot list with the live list:

```python
def is_stale(self, routes: Sequence[object]) -> bool:
    return self._routes != routes
```

The snapshot holds the same route objects as the live list. Comparing an object with itself is always equal, so changing `path`, `path_regex` or `param_convertors` on a route in the list never triggers a rebuild. I ran a probe in both trees: it serves `/a` once, then reassigns the route's path to `/b` (recompiling it with `compile_path`), then requests `/b`:

```text
# main
P4 after mutate: GET '/b' -> 200 'a'
# this PR
P4 after mutate: GET '/b' -> 404 'Not Found'
```

The same check has a cost-side effect, found by a finder: when `router.routes` is a tuple, a list never equals a tuple, so the index is rebuilt on every request.

> 🔧 **Fix:** The index should be invalidated by the same data it is built from (each route's identity, type and path), or the docs should state that changing a route in place is unsupported. Replacing, reordering and appending routes must keep triggering a rebuild.

---

### 🟡 4 · The index's ordering, redirect and rebuild branches lack tests

`starlette/_route_index.py` and `starlette/routing.py` change, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| prefix route registered before an exact route, with no fallback route in front | `[Route("/resource/{name}"), Route("/resource/item")]`, GET `/resource/item` | the prefix route wins. The added ordering test puts `Host` first, so it only checks fallback-first |
| 405 found across groups | `[Route("/a/{x}", methods=["POST"]), Route("/a/b", methods=["PUT"])]`, GET `/a/b` | 405 with `Allow: POST` |
| redirect_slashes lookup through the index for an exact route | `[Route("/foo/")]`, GET `/foo` without following redirects | 307 to `/foo/` |
| append after the first request | serve one request, then `router.routes.append(Route("/new", ...))`, then GET `/new` | 200 |
| subclass contract (#1) | a `Route` subclass whose `matches()` accepts a path outside its declared `path` | whichever behaviour the maintainers choose for #1, pinned by a test |

`test_route_subclass_uses_declared_path` also passes on main, so it doesn't test the index.

> 🔧 **Fix:** Each row needs a test that goes red when that index branch is broken or reverted, and the existing routing tests must keep passing.

---

Not executed and out of scope: a finder showed that `routes[index]` raises `TypeError` when `router.routes` is a non-subscriptable iterable, and that a `Router` subclass that skips `super().__init__` raises `AttributeError`. Both are unusual setups, so neither got a card. The scratch worktrees and probe scripts were removed after the review. Nothing was posted, and the full test suite was not run.
