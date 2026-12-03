## 🔴 Wrong shape. Talk before more code.

Routing every automatic `OPTIONS` rule through one shared `"_automatic_options"` endpoint breaks Flask's blueprint lifecycle hooks, Werkzeug's per-endpoint redirect machinery, and `url_for(..., _method="OPTIONS")`; the central mechanism needs to be reconsidered before fixing #3, #5, #6, and #7.

| # |  | What | Where |
|---|---|---|---|
| 1 | 🔴 BLOCKER | Single `_automatic_options` endpoint strips blueprint identity and skips blueprint hooks on `OPTIONS` requests | `src/flask/sansio/app.py:660` |
| 2 | 🔴 BLOCKER | Shared `_automatic_options` endpoint causes Werkzeug to cross-redirect `OPTIONS` requests to unrelated routes | `src/flask/sansio/app.py:660` |
| 3 | 🔴 BLOCKER | `routes_command` mutates `rule.methods` in place, routing later `OPTIONS` requests to the user's view | `src/flask/cli.py:1078` |
| 4 | 🔴 BLOCKER | Removing `OPTIONS` from `rule_obj.methods` breaks `url_for(..., _method="OPTIONS")` | `src/flask/sansio/app.py:645` |
| 5 | 🔴 BLOCKER | Explicit `provide_automatic_options=True` with `OPTIONS` in `methods` invokes the view instead of automatic `OPTIONS` | `src/flask/sansio/app.py:645` |
| 6 | 🔴 BLOCKER | `_static_view` drops `**kw` forwarding and breaks parameterized static routes | `src/flask/app.py:1621` |
| 7 | 🟡 DESIGN | `sansio.App` emits `_automatic_options` rules without owning the handler, and hardcodes the name in three files | `src/flask/sansio/app.py:663` |

---

### 🔴 1 · Single `_automatic_options` endpoint strips blueprint identity and skips blueprint hooks on `OPTIONS` requests

`src/flask/sansio/app.py:660` · Any blueprint `before_request`, `after_request`, `teardown_request`, `url_value_preprocessor`, or `errorhandler` (including CORS preflight headers added in `bp.after_request`) silently stops running on `OPTIONS` requests.

`App.add_url_rule` at `src/flask/sansio/app.py:660` registers every automatic `OPTIONS` rule under the flat endpoint name `"_automatic_options"`:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",  # ← replaces "bp.view" on OPTIONS
                        **options,
                    )
                )
```

`Request.blueprint` at `src/flask/wrappers.py:173` derives the active blueprint from `self.endpoint`:

```python
        endpoint = self.endpoint

        if endpoint is not None and "." in endpoint:  # ← False for "_automatic_options"
            return endpoint.rpartition(".")[0]

        return None
```

`Flask.process_response` at `src/flask/app.py:1403` (along with `preprocess_request` at `src/flask/app.py:1370`, `do_teardown_request` at `src/flask/app.py:1435`, and error handler lookup at `src/flask/app.py:861`) iterates `ctx.request.blueprints`, which is now empty on `OPTIONS`:

```python
        for name in chain(ctx.request.blueprints, (None,)):  # ← blueprint hooks skipped
            if name in self.after_request_funcs:
                for func in reversed(self.after_request_funcs[name]):
                    response = self.ensure_sync(func)(response)
```

Running an `OPTIONS` request against a blueprint `bp` with `bp.before_request` and `bp.after_request` setting `X-CORS: 1` demonstrates the regression:

```pycon
# main
>>> r = c.options("/api/items")
>>> (r.status_code, r.headers.get("X-CORS"), seen)
(200, '1', [('bp_before', 'api.get_items', 'api'), ('bp_after', 'api.get_items', 'api')])

# this PR
>>> r = c.options("/api/items")
>>> (r.status_code, r.headers.get("X-CORS"), seen)
(200, None, [])
```

> 🔧 **Fix:** `OPTIONS` requests to a blueprint route must preserve the route's blueprint lifecycle hooks (`before_request`, `after_request`, `teardown_request`, `url_value_preprocessor`, and error handlers) and `request.blueprint` / `request.endpoint` identity, while automatic `OPTIONS` responses still return the full `Allow` header.

---

### 🔴 2 · Shared `_automatic_options` endpoint causes Werkzeug to cross-redirect `OPTIONS` requests to unrelated routes

`src/flask/sansio/app.py:660` · Because every route's automatic `OPTIONS` rule is stored under the same endpoint in Werkzeug's `url_map`, `OPTIONS` requests to routes that share a parameter name with another route's `defaults`, or routes that use `alias=True`, get `308` redirected to unrelated endpoints.

`App.add_url_rule` at `src/flask/sansio/app.py:660` forwards `**options` (including `defaults` and `alias`) into a rule sharing `endpoint="_automatic_options"`:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",  # ← pools all routes into one bucket
                        **options,
                    )
                )
```

Werkzeug's `MapAdapter.get_default_redirect` at `werkzeug/routing/map.py:730` assumes every rule in `_rules_by_endpoint[rule.endpoint]` belongs to the same resource:

```python
        for r in self.map._rules_by_endpoint[rule.endpoint]:  # ← scans every OPTIONS rule in the app
            if r is rule:
                break
            if r.provides_defaults_for(rule) and r.suitable_for(values, method):
                values.update(r.defaults)  # type: ignore
                domain_part, path = r.build(values)  # type: ignore
                return self.make_redirect_url(path, query_args, domain_part=domain_part)
```

Likewise, Werkzeug's `StateMachineMatcher.match` at `werkzeug/routing/matcher.py:198` redirects `alias=True` rules by rebuilding `rule.endpoint`, which now resolves against the first matching `_automatic_options` rule in the app:

```python
            if rule.alias and rule.map.redirect_defaults:
                raise RequestAliasRedirect(result, rule.endpoint)  # ← builds "_automatic_options"
```

With `/posts/` (`defaults={"page": 1}`) and `/users/<int:page>` on one app, and `/first/<int:id>` plus `/second/<int:id>` aliased by `/old-second/<int:id>` on another, `OPTIONS` redirects to the wrong route:

```pycon
# main
>>> r2 = c2.options("/users/1")
>>> (r2.status_code, r2.headers.get("Location"), r2.headers.get("Allow"))
(200, None, 'OPTIONS, GET, HEAD')
>>> r3 = c3.options("/old-second/5")
>>> (r3.status_code, r3.headers.get("Location"))
(308, 'http://localhost/second/5')

# this PR
>>> r2 = c2.options("/users/1")
>>> (r2.status_code, r2.headers.get("Location"), r2.headers.get("Allow"))
(308, 'http://localhost/posts/', None)
>>> r3 = c3.options("/old-second/5")
>>> (r3.status_code, r3.headers.get("Location"))
(308, 'http://localhost/first/5')
```

> 🔧 **Fix:** Automatic `OPTIONS` handling must not group unrelated routes under a single Werkzeug endpoint; `defaults` and `alias=True` redirects on `OPTIONS` must stay scoped to the matched route's own endpoint while default/alias redirects on `GET` keep working.

---

### 🔴 3 · `routes_command` mutates `rule.methods` in place, routing later `OPTIONS` requests to the user's view

`src/flask/cli.py:1078` · Invoking `routes_command` in-process mutates every route's `rule.methods` set in place to include `"OPTIONS"`, causing subsequent `OPTIONS` requests on that app to match the user's rule first and execute the user's view function instead of `_options_view`.

`routes_command` at `src/flask/cli.py:1078` aliases `rule.methods` instead of copying it before calling `.add("OPTIONS")`:

```python
        methods = rule.methods or set()  # ← aliases the Rule's mutable set

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")  # ← mutates rule.methods in place

        row = [rule.endpoint, ", ".join(sorted(methods - ignored_methods))]
```

Werkzeug's `Rule.__init__` at `werkzeug/routing/rules.py:504` stores `self.methods` as a plain mutable `set`:

```python
        self.methods = methods
```

Because `rule_obj` was added to `url_map` before the `_automatic_options` rule, running `routes_command` on an app with `@app.get("/hello")` permanently hijacks `OPTIONS /hello`:

```pycon
# main
>>> app.test_client().options("/hello").data, called
(b'', [])
>>> app.test_cli_runner().invoke(routes_command).exit_code
0
>>> app.test_client().options("/hello").data, called
(b'', [])

# this PR
>>> app.test_client().options("/hello").data, called
(b'', [])
>>> app.test_cli_runner().invoke(routes_command).exit_code
0
>>> app.test_client().options("/hello").data, called
(b'hi', ['hello'])
```

> 🔧 **Fix:** Inspecting routes in `routes_command` must not mutate `rule.methods` on any `Rule`, while `flask routes` and `flask routes --all-methods` keep displaying the same methods output.

---

### 🔴 4 · Removing `OPTIONS` from `rule_obj.methods` breaks `url_for(..., _method="OPTIONS")`

`src/flask/sansio/app.py:645` · Callers that build a URL for an endpoint with `_method="OPTIONS"` now fail with `BuildError` instead of returning the route's URL.

`App.add_url_rule` at `src/flask/sansio/app.py:645` no longer adds `"OPTIONS"` to `rule_obj.methods` when `provide_automatic_options` is true:

```python
        rule_obj = self.url_rule_class(
            rule, methods=methods, endpoint=endpoint, **options  # ← "OPTIONS" omitted
        )
        rule_obj.provide_automatic_options = provide_automatic_options  # type: ignore[attr-defined]
        self.url_map.add(rule_obj)
```

Werkzeug's `MapAdapter._partial_build` at `werkzeug/routing/map.py:812` only searches rules registered under the requested `endpoint`, none of which now accept `"OPTIONS"`:

```python
        for rule in self.map._rules_by_endpoint.get(endpoint, ()):
            if rule.suitable_for(values, method):  # ← False when method == "OPTIONS"
```

Calling `url_for("hello5", _method="OPTIONS")` for `@app.get("/hello")` fails on this PR:

```pycon
# main
>>> url_for("hello5", _method="OPTIONS")
'/hello'

# this PR
>>> url_for("hello5", _method="OPTIONS")
BuildError: Could not build url for endpoint 'hello5' ('OPTIONS'). Did you mean to use methods ['GET', 'HEAD']?
```

> 🔧 **Fix:** `url_for(endpoint, _method="OPTIONS")` must keep building URLs for endpoints that provide automatic `OPTIONS`, without regressing `url_for` for other methods.

---

### 🔴 5 · Explicit `provide_automatic_options=True` with `OPTIONS` in `methods` invokes the view instead of automatic `OPTIONS`

`src/flask/sansio/app.py:645` · Routes registered with both `"OPTIONS"` in `methods` and `provide_automatic_options=True` now execute the user's view function on `OPTIONS` requests instead of returning the automatic `OPTIONS` response.

`App.add_url_rule` at `src/flask/sansio/app.py:645` adds `rule_obj` to `self.url_map` before the `_automatic_options` rule at line 662, while `Flask.dispatch_request` no longer checks `rule.provide_automatic_options`:

```python
        rule_obj = self.url_rule_class(
            rule, methods=methods, endpoint=endpoint, **options
        )
        rule_obj.provide_automatic_options = provide_automatic_options  # type: ignore[attr-defined]
        self.url_map.add(rule_obj)  # ← matches OPTIONS first when "OPTIONS" in methods
...
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",  # ← unreachable behind rule_obj
                        **options,
                    )
                )
```

For `@app.route("/x", methods=["GET", "OPTIONS"], provide_automatic_options=True)`, `OPTIONS /x` now invokes the view:

```pycon
# main
>>> r = app.test_client().options("/x")
>>> (r.status_code, r.data, r.headers.get("Allow"))
(200, b'', 'GET, HEAD, OPTIONS')

# this PR
>>> r = app.test_client().options("/x")
>>> (r.status_code, r.data, r.headers.get("Allow"))
(200, b'view_called', None)
```

> 🔧 **Fix:** When `provide_automatic_options=True` is explicitly set on a route whose `methods` includes `"OPTIONS"`, `OPTIONS` requests must still return the automatic `OPTIONS` response rather than invoking the view function, while routes with `provide_automatic_options=False` still invoke their custom `OPTIONS` handler.

---

### 🔴 6 · `_static_view` drops `**kw` forwarding and breaks parameterized static routes

`src/flask/app.py:1621` · Replacing `lambda **kw: self_ref().send_static_file(**kw)` with `_static_view(filename: str)` breaks `Flask` subclasses that include URL variables in `static_url_path` or `static_host` and accept them in `send_static_file`.

`Flask.__init__` at `src/flask/app.py:355` now registers `_static_view` as the `"static"` endpoint:

```python
            self.add_url_rule(
                f"{self.static_url_path}/<path:filename>",
                endpoint="static",
                host=static_host,
                view_func=_static_view,
            )
```

`_static_view` at `src/flask/app.py:1621` only accepts `filename`:

```python
def _static_view(filename: str) -> Response:  # ← rejects any extra URL variable
    return app_ctx.app.send_static_file(filename)
```

On a `CustomFlask` subclass with `static_url_path="/<lang>/static"` and `def send_static_file(self, filename, lang="en")`, requests that worked on `main` now raise `TypeError` (500):

```pycon
# main
>>> appS2.test_client().get("/en/static/foo.txt").data
b'en:foo.txt'

# this PR
>>> appS2.test_client().get("/en/static/foo.txt").status_code
500  # TypeError: _static_view() got an unexpected keyword argument 'lang'
```

> 🔧 **Fix:** The static view wrapper must forward arbitrary keyword arguments to `send_static_file` just as the previous lambda did, while still avoiding a reference cycle between the app and its static view.

---

### 🟡 7 · `sansio.App` emits `_automatic_options` rules without owning the handler, and hardcodes the name in three files

`src/flask/sansio/app.py:663` · `flask.sansio.app.App` is a shared base class (used by subclasses outside `flask.app`, such as Quart), yet `sansio.App.add_url_rule` now adds `"_automatic_options"` rules to `self.url_map` without registering a view for that endpoint, and repeats the magic string across three modules.

`App.add_url_rule` at `src/flask/sansio/app.py:663` hardcodes the endpoint name when adding the rule:

```python
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",  # ← copy 1, no handler in sansio.App
                        **options,
                    )
```

`Flask.__init__` at `src/flask/app.py:362` is the only place that binds a view function for it:

```python
        self.view_functions["_automatic_options"] = _options_view  # ← copy 2
```

`routes_command` at `src/flask/cli.py:1075` filters it out by repeating the same literal:

```python
        if rule.endpoint == "_automatic_options":  # ← copy 3
            continue
```

Any `sansio.App` subclass that inherits `add_url_rule` without knowing to populate `self.view_functions["_automatic_options"]` will fail with `KeyError: '_automatic_options'` on `OPTIONS` requests, and renaming the sentinel requires lockstep edits in three files.

> 🔧 **Fix:** If an internal endpoint name is kept at all, define it in one place and make `sansio.App` own or declare the contract with its subclasses rather than relying on `Flask.__init__` to bind an undocumented string.
