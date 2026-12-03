## 🟠 Ship after #1.

Fix #1 before merge. The index decides which routes to try by reading `route.path`, so any route whose `matches()` accepts something else stops matching, and it fails without any error. #2 and #3 can follow.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Routes that match more than their declared `path` now return 404 or 307 with no error | `starlette/routing.py:679` |
| 2 | 🟡 DESIGN | The index snapshot can go stale, or be rebuilt on every request | `starlette/_route_index.py:16` |
| 3 | 🟡 DESIGN | The new tests don't cover the index's ordering and routing branches | `starlette/routing.py` |

---

### 🔴 1 · Routes that match more than their declared `path` now return 404 or 307 with no error

`starlette/routing.py:679` · Apps that change how a route matches on the instance, such as the common "optional trailing slash" and case-insensitive recipes, start returning 307 or 404 after upgrading, and nothing tells them why.

`_candidate_routes` files each route by its declared string and convertors. It never asks the route what it actually matches:

```python
                if isinstance(route, (Route, WebSocketRoute)):
                    if route.param_convertors:
                        route_index.add_prefix(index, route.path)
                    else:
                        route_index.add_exact(index, route.path)  # ← key is .path, but matches() uses .path_regex
```

The new docs paragraph at `docs/routing.md:279` only limits *subclasses*. A plain `Route` whose `path_regex` was rebound is outside it, yet it changes behavior. I ran this script against both trees: `about = Route("/about", PlainTextResponse("about")); about.path_regex = re.compile(r"^/about/?$")`, then a `TestClient(Router(routes=[about]), follow_redirects=False)` was used to `GET /about/`.

```pycon
# main
200
# this PR
307
```

The finders saw the same pattern elsewhere:
- A `Route` subclass that lowercases the path, or accepts an alias path, went from 200 to 404.
- A `Route` whose `.path` was reassigned went from 200 to 404.
- A `Route` subclass that checks a header was skipped, and a different route answered the request.
- The exact-path dict also disagrees with the regex on a trailing newline: `/users%0A` returned 200 on main and 404 here.

The docs paragraph is the only place this rule exists. Nothing in the code detects a route it can't vouch for, so breaking the rule shows up as wrong responses in production rather than as an error.

> 🔧 **Fix:** a route whose matching the index can't derive from its declared path (an overridden `matches()`, or a `path_regex` that no longer matches what was compiled from `path`) stays a candidate for every path, as `Host` already does; plain built-in routes keep the fast path.

---

### 🟡 2 · The index snapshot can go stale, or be rebuilt on every request

`starlette/_route_index.py:16` · Editing a route in place leaves the old index serving 404s, and a non-list `routes` rebuilds the index on every request.

The staleness check compares the snapshot list with the live list:

```python
    def is_stale(self, routes: Sequence[object]) -> bool:
        return self._routes != routes
```

This check has two problems:
- **Edits in place aren't seen.** List comparison treats the same object as equal to itself, so changing a route's `path`, `path_regex` or `param_convertors` after the first request never triggers a rebuild. Pass 2's probe gave 200 on main and 404 here.
- **Any non-list `routes` is always stale.** A snapshot list never equals a tuple. With 2000 routes in a tuple, the head run measured 300 µs per request in `_candidate_routes`, against 1.27 µs for the same routes in a list.

The codebase already handles a lazily built structure differently: build it once, then refuse later mutation. That is what `applications.py:105` does with `RuntimeError("Cannot add middleware after an application has started")`. This is a second, different cache-invalidation approach next to that one.

> 🔧 **Fix:** either rebuild when anything the index read from a route changes, or refuse/document mutation after first use like the middleware stack; in both cases, appending or replacing routes before startup still works.

---

### 🟡 3 · The new tests don't cover the index's ordering and routing branches

The change is in `starlette/routing.py` and `starlette/_route_index.py`. All three new tests pass on main as well, which is expected for a performance change. The problem is that they don't catch the index going wrong in the ways listed below.

In particular, the order test lists every route as a candidate. That triggers the `len(candidates) == len(routes)` shortcut, so a bug that concatenated the groups into a list instead of using `heapq.merge` still passed it.

| Case | Input | Expected |
|---|---|---|
| Merge order without the shortcut | `[Host("testserver", fb), Route("/r/{n}", pre), Route("/r/i", ex), Route("/other", o)]`, `GET /r/i` | `"fb"` |
| A prefix route registered before an exact route | `[Mount("/api", app=m), Route("/api/x", e)]`, `GET /api/x` | `"m"` |
| A Mount with a `{param}` first segment (fallback) before an exact route | `[Mount("/{v}", app=m), Route("/api/x", e)]`, `GET /api/x` | `"m"` |
| 405 where the first partial match comes from the prefix group | `[Route("/a/{x}", methods=["POST"]), Route("/a/b", methods=["PUT"])]`, `GET /a/b` | 405, `allow: POST` |
| redirect_slashes through the index | `[Route("/a/{x}/", …)]`, `GET /a/b` with no redirect following | 307 to `/a/b/` |
| root_path with a mounted sub-app | Mount `/sub` → Route `/x`, `root_path="/root"`, `GET /root/sub/x` | 200 |
| Same-length in-place reorder | `routes[:] = [Route("/p/y", "2"), Route("/p/{x}", "1")]` after one request, `GET /p/y` | `"2"` |
| A route that matches more than its declared path (#1) | `Route("/about")` with `path_regex` widened to `^/about/?$`, `GET /about/` | 200 |

> 🔧 **Fix:** each row has a test that goes red if the index breaks that case; the existing routing tests keep passing.

---

The scratch worktrees and probe scripts were removed, and nothing was posted.
