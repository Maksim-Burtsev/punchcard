## 🟡 Ship with care.

Nothing here has to block the merge. Two things should be settled in this PR: #1 asks how existing `Route`/`Mount` subclasses that now 404 without warning will learn about it, and #2 adds tests for two index branches that no test covers yet.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔵 QUESTION | Existing Route/Mount subclasses that match beyond their declared path now 404 with no signal | `starlette/routing.py:678` |
| 2 | 🟡 DESIGN | The root-mount and brace-prefix branches of the index have no test | `starlette/_route_index.py` |

---

### 🔵 1 · Existing Route/Mount subclasses that match beyond their declared path now 404 with no signal

`starlette/routing.py:678` · A user who upgrades and has a `Route` or `Mount` subclass that matches differently from its `path` (case-insensitive, an alias, an overridden `path_regex`) now gets 404 where they used to get 200, 405 or a slash redirect. Nothing is raised or logged to explain why.

The router now decides which routes can match by reading `route.path` and the route's class, not by asking the route:

```python
            for index, route in enumerate(routes):
                if isinstance(route, (Route, WebSocketRoute)):
                    if route.param_convertors:
                        route_index.add_prefix(index, route.path)  # ← keyed on the declared path
                    else:
                        route_index.add_exact(index, route.path)   # ← an overridden matches()/path_regex is never consulted for other paths
                elif isinstance(route, Mount):
                    route_index.add_prefix(index, route.path)
```

The new docs paragraph at `docs/routing.md:279` states this contract, so the rule itself is a decision and I'm not disputing it:

```markdown
A `Route`, `WebSocketRoute`, or `Mount` subclass may narrow matching or add
values to the child scope. It must not match paths outside its declared `path`.
```

The open part is migration. Before this change, the contract held for any subclass. Now it is only written in the docs, and nothing checks it at runtime. I ran a `CaseInsensitiveRoute("/about", methods=["GET"])` whose `matches()` lowercases the path, sending `GET /ABOUT` and `POST /ABOUT`:

```
# main
200 405
# this PR
404 404
```

The finders saw the same thing for a `Route` subclass with an overridden `path_regex`, a `Mount` alias (`/v1` → `/v2`), and the `redirect_slashes` probe. All of them silently return 404. Is this meant to ship in a minor release with only a docs line?

> 🔧 **Fix:** Decide how an existing subclass that matches outside its `path` finds out: a deprecation period, a detectable opt-out, or a release note that names the break. Built-in `Route`/`Mount` should keep their indexed fast path whichever you choose.

---

### 🟡 2 · The root-mount and brace-prefix branches of the index have no test

`starlette/_route_index.py` changes, and no test reaches these cases:

| Case | Input | Expected |
|---|---|---|
| a root `Mount` is placed in the fallback group (the `not segment` branch) | `Router([Mount("/", routes=[Route("/foo", ...)]), Route("/bar", ...)])`, `GET /foo` | 200 from the mounted route. If the `not segment` check is removed, the mount is keyed under `""` and this returns 404, yet all 90 `test_routing.py` tests still pass. |
| a `Mount` whose first segment contains a parameter is dispatched, not only reversed by `url_path_for` | `Router([Mount("/{v}/x", routes=[Route("/y", ...)])])`, `GET /1/x/y` | 200, with `v == "1"` in path params |

> 🔧 **Fix:** Each row needs a test that goes red when its branch of `add_prefix` is broken. The existing routing tests must keep passing.

Out of scope, but worth noting: fixed-path routes no longer match a path with a trailing `\n` (`/foo%0A`). That only matched before because of Python's `$` anchor, and routes with path parameters still match it.
