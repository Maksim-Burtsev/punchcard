## 🟡 Ship with care.

None of these findings blocks the merge. #1 changes which endpoint some requests reach, so close it in this PR if you can. #2 asks for a decision about subclasses that already exist. #3 lists tests that should come with the index.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🟡 DESIGN | The index has its own copy of the static-route matching rule, and it already disagrees with the route's regex | `starlette/routing.py:679` |
| 2 | 🔵 QUESTION | Existing subclasses that match more broadly now return 404 with no signal | `docs/routing.md:279` |
| 3 | 🟡 DESIGN | The index groups and their ordering have gaps no test reaches | `starlette/_route_index.py` |

---

### 🟡 1 · The index has its own copy of the static-route matching rule, and it already disagrees with the route's regex

`starlette/routing.py:679` · A request such as `/foo%0A` now reaches a different endpoint than on `main`, and every future change to `compile_path` has to be made a second time in the index.

`_candidate_routes` decides that a route with no parameters matches by plain string equality on `route.path`:

```python
                if isinstance(route, (Route, WebSocketRoute)):
                    if route.param_convertors:
                        route_index.add_prefix(index, route.path)
                    else:
                        route_index.add_exact(index, route.path)
```

The route itself decides with the regex that `compile_path` builds at `starlette/routing.py:161`. Python's `$` also matches just before a trailing newline:

```python
        path_regex += re.escape(path[idx:]) + "$"
```

The index looks up the raw request path at `starlette/_route_index.py:34`, so `/foo\n` finds no exact entry and `Route("/foo")` is never offered:

```python
        exact = self._exact.get(path)
```

I ran `Router([Route("/foo", ...foo), Route("/{x}", ...catch), ...])` against both trees. The static route lost to a route registered after it, so first-registered-wins broke for this input:

```pycon
# main
/foo%0A 200 foo
# this PR
/foo%0A 200 catch
```

Arguably the new answer is better. The real problem is that "what a static route matches" now lives in two places that answer differently, and the PR description claims dispatch is unchanged. If `compile_path` later gains a flag or optional trailing-slash support, the index will silently drop routes.

> 🔧 **Fix:** Derive the index key for a route and the route's own matcher from one definition. The index must offer a route for every path that route's matcher accepts, or the narrowing must be stated as a deliberate behavior change and pinned by a test. `/foo` and `/users/{id}` must dispatch exactly as they do today.

---

### 🔵 2 · Existing subclasses that match more broadly now return 404 with no signal

`docs/routing.md:279` · Apps that subclass `Route` or `Mount` to match more than the declared `path` start returning 404 after upgrading, with no warning and no error.

The diff states the new contract in the docs:

```markdown
A `Route`, `WebSocketRoute`, or `Mount` subclass may narrow matching or add
values to the child scope. It must not match paths outside its declared `path`.
Implement `BaseRoute` directly when you need independent path-matching behavior.
```

Nothing in code enforces it. The router indexes any `isinstance(route, Route)` by its declared path, whatever `matches` or `path_regex` the subclass overrides. I ran a subclass that only recompiles `path_regex` with `re.IGNORECASE` and requested `/USERS` on `Router([CaseInsensitiveRoute("/users", ...)])`:

```pycon
# main
200 users
# this PR
404 Not Found
```

The same silent 404 happens for a subclass that overrides `matches` to accept an alias path, and the `redirect_slashes` fallback is lost too (307 on `main`, 404 here). Was a release note, a deprecation period, or an opt-out considered for routes whose matching is overridden?

> 🔧 **Fix:** Decide who is responsible for declaring that a route can be indexed. Either the route declares it, so an overridden matcher falls back to being tried on every request, or the release notes call out the break. Subclasses that only narrow matching or annotate the scope must stay indexed.

---

### 🟡 3 · The index groups and their ordering have gaps no test reaches

`starlette/_route_index.py` and the `_candidate_routes` / `redirect_slashes` paths in `starlette/routing.py` change dispatch, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| exact and prefix groups merged with no fallback | `[Route("/r/{n}"), Route("/r/item")]`, GET `/r/item` | the dynamic route wins, because it was registered first |
| a Mount ahead of an exact route under its prefix | `[Mount("/api", ...), Route("/api/x")]`, GET `/api/x` | the Mount handles it |
| redirect_slashes into the exact group | `[Route("/func")]`, GET `/func/` | 307 to `/func` |
| a Mount whose first segment is dynamic | `Mount("/{org}/x", routes=[...])`, GET `/acme/x/y` | dispatched to the mounted route (today only `url_path_for` touches such a Mount) |
| an empty-path root Mount | `[Route("/x"), Mount("", app)]`, GET `/y` | the Mount handles it |
| a Route and a WebSocketRoute on the same exact path | both at `/ws`, one HTTP GET and one websocket connect | each reaches its own route |
| a subclass that widens matching | an `IGNORECASE` subclass of `Route("/users")`, GET `/USERS` | whatever #2 decides, pinned |

> 🔧 **Fix:** Each row needs a test that goes red when the index drops or misorders that candidate. The existing routing tests must keep passing.

---

Out of scope, but worth a look: the index snapshot only notices list-level changes. A route whose `path` is changed in place keeps its old index key. If `router.routes` is set to a tuple, the index is rebuilt on every request because a list never equals a tuple.
