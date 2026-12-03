## 🔴 Wrong shape. Talk before more code.

Under this change, every automatic OPTIONS request is matched by one shared internal endpoint instead of the route it was sent to. As a result, blueprint hooks stop running on preflights (#1) and some OPTIONS requests redirect to a different route (#2). Adjusting the code won't fix either one: the routing design itself has to keep the route's own identity, so agree on the approach before polishing #3–#7.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | OPTIONS requests lose their route's endpoint, so blueprint hooks and endpoint-keyed checks stop running on preflights | `src/flask/sansio/app.py:660` |
| 2 | 🔴 BLOCKER | All internal rules share one endpoint, so another view's `defaults` can redirect an OPTIONS request to an unrelated URL | `src/flask/sansio/app.py:662` |
| 3 | 🟡 DESIGN | The Sans-IO layer now adds rules whose view only `flask.Flask` registers | `src/flask/app.py:362` |
| 4 | 🟡 DESIGN | `flask routes` writes OPTIONS into the live rule and changes how the app dispatches | `src/flask/cli.py:1078` |
| 5 | 🟡 DESIGN | `rule.methods` no longer lists OPTIONS, and `url_for(..., _method="OPTIONS")` now raises, with no changelog entry | `src/flask/sansio/app.py:645` |
| 6 | 🔵 QUESTION | A view whose `required_methods` include OPTIONS no longer gets automatic options | `src/flask/sansio/app.py:632` |
| 7 | 🟡 DESIGN | No test goes red if the routing change is reverted | `src/flask/sansio/app.py`, `src/flask/app.py`, `src/flask/cli.py` |

---

### 🔴 1 · OPTIONS requests lose their route's endpoint, so blueprint hooks and endpoint-keyed checks stop running on preflights

`src/flask/sansio/app.py:660` · Any app that sets CORS headers or does auth in a blueprint's `after_request`/`before_request`, or keys checks on `request.endpoint`, now handles preflights differently.

The diff registers a second rule for every route, and every one of these rules gets the same endpoint name:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",   # ← every route's OPTIONS now resolves here
                        **options,
                    )
                )
            except Exception:
                pass
```

`request.blueprint` is derived from the endpoint, so an OPTIONS request to `/api/items` no longer belongs to the `api` blueprint. In the run below, `app` has a blueprint `api` whose `after_request` sets `Access-Control-Allow-Origin: *`, and an app-level `before_request` that records `request.endpoint`:

```pycon
# main
>>> r = cl.options("/api/items"); r.status_code, r.headers.get("Access-Control-Allow-Origin"), seen[-1]
200 * api.items
# this PR
200 None _automatic_options
```

One finder also ran an app-level `before_request` that allow-lists endpoints by name. OPTIONS to an allow-listed route returned 200 on main and 401 on this PR. Blueprint `url_value_preprocessor`s and blueprint error handlers are skipped for the same reason.

> 🔧 **Fix:** an OPTIONS request answered automatically must still report the route's own endpoint and blueprint, so the app's and blueprint's request hooks run exactly as they do on main.

---

### 🔴 2 · All internal rules share one endpoint, so another view's `defaults` can redirect an OPTIONS request to an unrelated URL

`src/flask/sansio/app.py:662` · A preflight to a real URL can get a 308 to some other route, with no `Allow` header.

Werkzeug's default-redirect check compares rules that share an endpoint. Now every route's OPTIONS rule shares one:

```python
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",   # ← /a/ (defaults x=1) and /c/<int:x> are now "the same endpoint"
```

In the run below, view `a` is registered for `/a/` with `defaults={"x": 1}` and for `/b/<int:x>`. An unrelated view `c` is registered for `/c/<int:x>`:

```pycon
# main
>>> r = cl.options("/c/1"); r.status_code, r.headers.get("Location"), r.headers.get("Allow")
200 None GET, OPTIONS, HEAD
# this PR
308 http://localhost/a/ None
```

A finder reproduced the same redirect through a blueprint's `url_defaults={"lang": "en"}`: `OPTIONS /en/about` was sent to `/en/home`.

> 🔧 **Fix:** an OPTIONS request is answered for the URL that was requested and never redirected because of another view's defaults; on main, `OPTIONS /c/1` returns 200 with `Allow`.

---

### 🟡 3 · The Sans-IO layer now adds rules whose view only `flask.Flask` registers

`src/flask/app.py:362` · Frameworks built on `flask.sansio.App` other than `Flask` (Quart is the one named in `src/flask/sansio/README.md`) get `_automatic_options` rules that have no view to dispatch to.

The rule is added in the shared `sansio.App.add_url_rule` (#1's snippet), but the view that serves it is registered only in `Flask.__init__`:

```python
        self.view_functions["_automatic_options"] = _options_view
```

On main, that layer added an attribute that each subclass's dispatch interpreted. Now it emits an endpoint that each subclass must know to serve. A finder ran a minimal `sansio.App` subclass. On main, an OPTIONS match returned the route's endpoint (`view registered: True`, `provide_automatic_options` set). On this PR, the match returned `_automatic_options`, which had no view, and the matched rule had no `provide_automatic_options` attribute. A Quart-style dispatch that still checks the old attribute would fall through to a missing view function; Quart itself was not installed, so that last step was not run. The string `"_automatic_options"` is now spelled out separately in `sansio/app.py`, `app.py`, `cli.py` and `tests/test_cli.py`.

> 🔧 **Fix:** the layer that adds the internal rule also owns the view that serves it, so any `sansio.App` subclass answers automatic OPTIONS without extra work. Flask's own OPTIONS behavior stays as it is on main.

---

### 🟡 4 · `flask routes` writes OPTIONS into the live rule and changes how the app dispatches

`src/flask/cli.py:1078` · After `routes` runs in the same process (CliRunner tests, embedded CLIs), OPTIONS requests go to the user's view instead of the automatic response.

The loop takes the rule's own method set and adds to it in place:

```python
        methods = rule.methods or set()   # ← the Rule's own set, not a copy

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")        # ← the live url_map now routes OPTIONS to the view
```

In the run below, the view `q` on `/q` (GET, POST) returns `"q-view:" + request.method`, and `routes_command` is invoked through `app.test_cli_runner()`:

```pycon
# main
>>> sorted(rule.methods); runner.invoke(routes_command, ["--all-methods"]); sorted(rule.methods)
['GET', 'HEAD', 'OPTIONS', 'POST']
['GET', 'HEAD', 'OPTIONS', 'POST']
>>> r = client.options("/q"); r.status_code, r.data, r.headers.get("Allow")
200 b'' OPTIONS, GET, HEAD, POST
# this PR
['GET', 'HEAD', 'POST']
['GET', 'HEAD', 'OPTIONS', 'POST']
200 b'q-view:OPTIONS' None
```

> 🔧 **Fix:** listing routes leaves every rule in `url_map` unchanged; the routes listing still shows OPTIONS for rules that provide it automatically.

---

### 🟡 5 · `rule.methods` no longer lists OPTIONS, and `url_for(..., _method="OPTIONS")` now raises, with no changelog entry

`src/flask/sansio/app.py:645` · Extensions and tools that read `rule.methods` (API docs, CORS helpers), and callers that build URLs with `_method="OPTIONS"`, see a different public shape. Nothing in `CHANGES.rst` or the docs mentions it.

The route's own rule is now built without OPTIONS:

```python
        rule_obj = self.url_rule_class(
            rule, methods=methods, endpoint=endpoint, **options
        )
```

A finder ran `url_for("b", _method="OPTIONS", x=2)`. On main it returned `/b/2`. On this PR it raised `BuildError ... Did you mean to use methods ['GET', 'HEAD']?`. During an OPTIONS request, `request.url_rule.methods` is now `['OPTIONS']` on the internal rule. The diff's own cli change, which adds OPTIONS back for display, shows that consumers of `rule.methods` need updating.

> 🔧 **Fix:** either `rule.methods` and URL building for OPTIONS keep working as on main, or the change carries a changelog entry that names the new shape for extension authors.

---

### 🔵 6 · A view whose `required_methods` include OPTIONS no longer gets automatic options

`src/flask/sansio/app.py:632` · Moving this line changes behavior: `required_methods` are now merged before the automatic-options decision.

The merge now runs before the `"OPTIONS" not in methods` test:

```python
        methods |= set(getattr(view_func, "required_methods", ()))
```

A finder ran a view with `required_methods = {"OPTIONS"}`. On main it returned `200 b''` with `Allow: GET, OPTIONS, HEAD`. On this PR the view itself was called (`b'VIEW CALLED OPTIONS'`) and the response had no `Allow` header. This may be the more sensible behavior, but the description doesn't mention it. Is it intended?

> 🔧 **Fix:** either keep main's decision order, or state the change in the changelog and pin it with a test.

---

### 🟡 7 · No test goes red if the routing change is reverted

`src/flask/sansio/app.py`, `src/flask/app.py` and `src/flask/cli.py` change. The diff's new and edited tests all pass against main's source (8 passed with this PR's `test_basic.py`/`test_cli.py` on the base tree), and nothing reaches these cases:

| Case | Input | Expected |
|---|---|---|
| `routes` leaves the map untouched | invoke `routes`, then `client.options("/")` | the rule's `methods` are unchanged and the response is the automatic one, with an empty body and `Allow` set |
| URL building for OPTIONS | `url_for("index", _method="OPTIONS")` | whichever contract is chosen in #5 is pinned |
| `required_methods` include OPTIONS | a view with `required_methods = {"OPTIONS"}`, then an OPTIONS request | whichever behavior is chosen in #6 is pinned |
| several views on one URL under Werkzeug < 3.2 | `@app.get("/r")` and `@app.post("/r")` with different functions | OPTIONS returns one `Allow` containing GET, HEAD, OPTIONS, POST, and `flask routes` lists each endpoint once |

> 🔧 **Fix:** each row has a test that fails with the change reverted, and the existing OPTIONS tests in `tests/test_basic.py` keep passing.
