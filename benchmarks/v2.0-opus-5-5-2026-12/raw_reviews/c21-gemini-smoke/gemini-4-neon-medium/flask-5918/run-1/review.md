## 🔴 Wrong shape. Talk before more code.

Routing automatic `OPTIONS` through a separate rule under one shared `"_automatic_options"` endpoint breaks Flask's blueprint request lifecycle and Werkzeug's per-endpoint routing invariants; the central mechanism needs to be reconsidered before patching around its fallout.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | Shared `_automatic_options` endpoint drops blueprint hooks on `OPTIONS` requests | `src/flask/sansio/app.py:660` |
| 2 | 🔴 BLOCKER | Shared `_automatic_options` endpoint cross-wires `redirect_defaults` and `alias` across unrelated routes | `src/flask/sansio/app.py:660` |
| 3 | 🔴 BLOCKER | `flask routes` mutates `rule.methods` in place and routes subsequent `OPTIONS` to the view | `src/flask/cli.py:1078` |
| 4 | 🔴 BLOCKER | Explicit `provide_automatic_options=True` with `"OPTIONS"` in `methods` now executes the view | `src/flask/sansio/app.py:645` |
| 5 | 🟡 DESIGN | `url_for(endpoint, _method="OPTIONS")` now raises `BuildError` | `src/flask/sansio/app.py:645` |
| 6 | 🟡 DESIGN | `"_automatic_options"` is hardcoded across three modules and unregistered in `sansio.App` | `src/flask/sansio/app.py:666` |
| 7 | 🟡 DESIGN | Missing test for `flask routes --all-methods` when automatic options is disabled | `src/flask/cli.py` |

---

### 🔴 1 · Shared `_automatic_options` endpoint drops blueprint hooks on `OPTIONS` requests

`src/flask/sansio/app.py:660` · Every blueprint's `before_request`, `after_request`, `url_value_preprocessors`, `teardown_request`, and `errorhandler` hooks silently stop running on automatic `OPTIONS` requests — including blueprint-level CORS headers on browser preflights.

The diff registers every automatic `OPTIONS` rule under `endpoint="_automatic_options"` in `App.add_url_rule` at `src/flask/sansio/app.py:660`:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",  # ← replaces the route's blueprint-prefixed endpoint
                        **options,
                    )
                )
```

`Request.blueprint` derives the active blueprint from the matched rule's endpoint at `src/flask/wrappers.py:173`:

```python
        endpoint = self.endpoint

        if endpoint is not None and "." in endpoint:  # ← "_automatic_options" has no "." → returns None
            return endpoint.rpartition(".")[0]

        return None
```

Because `request.blueprints` is now empty, `Flask.preprocess_request` at `src/flask/app.py:1370` (and `process_response`, `do_teardown_request`, and `_find_error_handler`) skips every hook registered on the route's blueprint. Running `OPTIONS /api/items` against a blueprint `bp` that registers `@bp.before_request` and `@bp.after_request` (setting `X-CORS: ok`):

```pycon
>>> # main
>>> r = app.test_client().options("/api/items")
>>> (r.status_code, r.headers.get("X-CORS"), seen)
(200, 'ok', [('before', 'api.items', 'api'), ('after', 'api.items', 'api')])
>>> # this PR
>>> r = app.test_client().options("/api/items")
>>> (r.status_code, r.headers.get("X-CORS"), seen)
(200, None, [])
```

> 🔧 **Fix:** automatic `OPTIONS` requests must preserve the matched route's endpoint and blueprint identity so all blueprint request hooks and `request.endpoint`/`request.blueprint` readers behave identically to `main`, while still returning the default `OPTIONS` response.

---

### 🔴 2 · Shared `_automatic_options` endpoint cross-wires `redirect_defaults` and `alias` across unrelated routes

`src/flask/sansio/app.py:660` · Putting every route's automatic `OPTIONS` rule under the single endpoint `"_automatic_options"` collapses Werkzeug's per-endpoint grouping, causing `OPTIONS` requests on routes with shared parameter names or `alias=True` to 308-redirect to completely unrelated URLs.

`App.add_url_rule` forwards `**options` (including `defaults` and `alias`) into the shared `"_automatic_options"` rule at `src/flask/sansio/app.py:660`:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",  # ← all auto-OPTIONS rules share one endpoint bucket
                        **options,
                    )
                )
```

During matching, Werkzeug's `MapAdapter.get_default_redirect` scans every rule in `self.map._rules_by_endpoint[rule.endpoint]` at `werkzeug/routing/map.py:730`:

```python
        for r in self.map._rules_by_endpoint[rule.endpoint]:  # ← iterates unrelated routes under "_automatic_options"
            if r is rule:
                break
            if r.provides_defaults_for(rule) and r.suitable_for(values, method):
                values.update(r.defaults)  # type: ignore
                domain_part, path = r.build(values)  # type: ignore
                return self.make_redirect_url(path, query_args, domain_part=domain_part)
```

Similarly, `StateMachineMatcher.match` at `werkzeug/routing/matcher.py:198` raises `RequestAliasRedirect(result, rule.endpoint)`, which builds the redirect target from `endpoint="_automatic_options"` instead of the aliased endpoint. Running `OPTIONS /users/1` on an app with `@app.route("/posts", defaults={"page": 1})` and `@app.route("/users/<int:page>")`, and `OPTIONS /old` on an app with `@app.route("/unrelated")` and `@app.route("/old", alias=True, endpoint="target")`:

```pycon
>>> # main
>>> r2 = app2.test_client().options("/users/1")
>>> (r2.status_code, r2.headers.get("Location"), sorted(r2.allow))
(200, None, ['GET', 'HEAD', 'OPTIONS'])
>>> r3 = app3.test_client().options("/old")
>>> (r3.status_code, r3.headers.get("Location"))
(308, 'http://localhost/target')
>>> # this PR
>>> r2 = app2.test_client().options("/users/1")
>>> (r2.status_code, r2.headers.get("Location"), sorted(r2.allow))
(308, 'http://localhost/posts', [])
>>> r3 = app3.test_client().options("/old")
>>> (r3.status_code, r3.headers.get("Location"))
(308, 'http://localhost/unrelated')
```

> 🔧 **Fix:** automatic `OPTIONS` handling must keep Werkzeug's per-endpoint isolation intact so `redirect_defaults` and `alias=True` only ever consider rules belonging to the same endpoint, while existing multi-rule `OPTIONS` responses keep returning the combined `Allow` header.

---

### 🔴 3 · `flask routes` mutates `rule.methods` in place and routes subsequent `OPTIONS` to the view

`src/flask/cli.py:1078` · Invoking `routes_command` mutates `Rule.methods` on every route with `provide_automatic_options=True`, causing any subsequent `OPTIONS` request in the same process to execute the user's view function instead of returning the automatic `OPTIONS` response.

In `routes_command` at `src/flask/cli.py:1078`, `methods` aliases `rule.methods` directly instead of copying it:

```python
        methods = rule.methods or set()  # ← aliases Werkzeug's mutable Rule.methods set

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")  # ← mutates rule.methods in place on the live url_map

        row = [rule.endpoint, ", ".join(sorted(methods - ignored_methods))]
```

Because `rule_obj` is registered in `StateMachineMatcher` before the `_automatic_options` rule and `dispatch_request` no longer checks `rule.provide_automatic_options`, mutating `rule_obj.methods` to include `"OPTIONS"` makes `rule_obj` match `OPTIONS` first and invoke the view function. On an app with `@app.route("/hello")` returning `"hello body"`:

```pycon
>>> # this PR
>>> [r.methods for r in app.url_map.iter_rules() if r.endpoint == "hello"]
[{'HEAD', 'GET'}]
>>> app.test_cli_runner().invoke(routes_command).exit_code
0
>>> [r.methods for r in app.url_map.iter_rules() if r.endpoint == "hello"]
[{'HEAD', 'GET', 'OPTIONS'}]
>>> r = app.test_client().options("/hello")
>>> (r.status_code, r.data)
(200, b'hello body')
```

> 🔧 **Fix:** `routes_command` must not mutate `rule.methods` on any rule in `current_app.url_map`; running `routes_command` must leave subsequent `OPTIONS` dispatch unchanged while still displaying `OPTIONS` under `--all-methods`.

---

### 🔴 4 · Explicit `provide_automatic_options=True` with `"OPTIONS"` in `methods` now executes the view

`src/flask/sansio/app.py:645` · A route that declares `methods=["GET", "OPTIONS"]` alongside `provide_automatic_options=True` now runs the view function on `OPTIONS` instead of returning the automatic `OPTIONS` response.

`App.add_url_rule` adds `rule_obj` with `"OPTIONS"` still in `methods` before adding the `_automatic_options` rule at `src/flask/sansio/app.py:645`:

```python
        rule_obj = self.url_rule_class(
            rule, methods=methods, endpoint=endpoint, **options  # ← contains "OPTIONS"
        )
        rule_obj.provide_automatic_options = provide_automatic_options  # type: ignore[attr-defined]
        self.url_map.add(rule_obj)  # ← registered first; matches OPTIONS before _automatic_options
```

Because the `provide_automatic_options` branch in `Flask.dispatch_request` was removed at `src/flask/app.py:981`, `StateMachineMatcher` matches `rule_obj` first and dispatches directly to the view. On an app with `@app.route("/explicit", methods=["GET", "OPTIONS"], provide_automatic_options=True)` returning `"view body"`:

```pycon
>>> # main
>>> r = app5.test_client().options("/explicit")
>>> (r.status_code, r.data, called5)
(200, b'', [])
>>> # this PR
>>> r = app5.test_client().options("/explicit")
>>> (r.status_code, r.data, called5)
(200, b'view body', ['explicit'])
```

> 🔧 **Fix:** whenever `provide_automatic_options` resolves to `True`, an `OPTIONS` request must produce the automatic options response rather than invoking the view function, even if `"OPTIONS"` is listed in `methods`; explicit `OPTIONS` views with `provide_automatic_options` unset or `False` must continue invoking the view.

---

### 🟡 5 · `url_for(endpoint, _method="OPTIONS")` now raises `BuildError`

`src/flask/sansio/app.py:645` · Callers that build a URL for an endpoint with `_method="OPTIONS"` fail with `BuildError` because `"OPTIONS"` is no longer in `rule_obj.methods`.

`App.add_url_rule` no longer adds `"OPTIONS"` to `methods` on `rule_obj` at `src/flask/sansio/app.py:645`:

```python
        rule_obj = self.url_rule_class(
            rule, methods=methods, endpoint=endpoint, **options  # ← omits "OPTIONS"
        )
```

On an app with `@app.route("/items")`:

```pycon
>>> # main
>>> with app.test_request_context("/"):
...     flask.url_for("items", _method="OPTIONS")
'/items'
>>> # this PR
>>> with app.test_request_context("/"):
...     flask.url_for("items", _method="OPTIONS")
Traceback (most recent call last):
  ...
werkzeug.routing.exceptions.BuildError: Could not build url for endpoint 'items' ('OPTIONS'). Did you mean to use methods ['GET', 'HEAD']?
```

> 🔧 **Fix:** decide whether `url_for(endpoint, _method="OPTIONS")` remains supported for automatic-options routes; if so, preserve `"OPTIONS"` on the endpoint's buildable methods, and if intentionally dropped, document the breaking change explicitly.

---

### 🟡 6 · `"_automatic_options"` is hardcoded across three modules and unregistered in `sansio.App`

`src/flask/sansio/app.py:666` · Any subclass of `flask.sansio.App` that does not know to populate `self.view_functions["_automatic_options"]` will raise `KeyError: '_automatic_options'` on every `OPTIONS` request, and the sentinel string is duplicated in three modules.

`sansio.App.add_url_rule` injects rules targeting `"_automatic_options"` at `src/flask/sansio/app.py:666`:

```python
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",  # ← copy 1: sansio.App emits the endpoint
                        **options,
```

Only `Flask.__init__` registers the handler at `src/flask/app.py:362`:

```python
        self.view_functions["_automatic_options"] = _options_view  # ← copy 2: only Flask wires it
```

And `routes_command` filters the same literal at `src/flask/cli.py:1075`:

```python
        if rule.endpoint == "_automatic_options":  # ← copy 3: CLI special-cases the literal
            continue
```

> 🔧 **Fix:** if an internal endpoint name survives the redesign, define it in one place and make `sansio.App` own or declare the contract that its subclasses must satisfy rather than leaving it implicit in `Flask.__init__`.

---

### 🟡 7 · Missing test for `flask routes --all-methods` when automatic options is disabled

`src/flask/cli.py` changes, and no test reaches this case:

| Case | Input | Expected |
|---|---|---|
| `routes --all-methods` on a route with automatic options disabled | app with `@app.get("/no-opt", provide_automatic_options=False)` invoked via `flask routes --all-methods` | the `/no-opt` row lists `GET, HEAD` and omits `OPTIONS` |

> 🔧 **Fix:** add a test for this row that goes red if the `provide_automatic_options` check in `routes_command` is removed; existing `TestRoutes` cases keep passing.
