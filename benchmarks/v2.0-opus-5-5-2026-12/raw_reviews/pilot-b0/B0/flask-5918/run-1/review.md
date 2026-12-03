## 🟠 Ship after #1, #2, #3.

Fix #1, #2 and #3 before merging: on OPTIONS requests, the shared `_automatic_options` rule skips blueprint hooks, redirects to unrelated views and ignores an explicit `provide_automatic_options`. #4 to #7 can go in this PR or a follow-up.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | OPTIONS requests lose their endpoint, so blueprint hooks and endpoint checks stop applying | `src/flask/sansio/app.py:660` |
| 2 | 🔴 BLOCKER | A route with `defaults` now redirects other views' OPTIONS requests to itself | `werkzeug/routing/rules.py:860` |
| 3 | 🔴 BLOCKER | Two explicit configurations now send OPTIONS to the user's view instead of the automatic response | `src/flask/sansio/app.py:630` |
| 4 | 🟡 DESIGN | The sansio layer registers an endpoint that only the WSGI `Flask` class can serve | `src/flask/app.py:362` |
| 5 | 🟡 DESIGN | `rule.methods` silently drops OPTIONS, breaking `url_for(..., _method="OPTIONS")` | `src/flask/sansio/app.py:645` |
| 6 | 🟡 DESIGN | `flask routes` writes OPTIONS into the live rule it is only meant to display | `src/flask/cli.py:1078` |
| 7 | 🟡 DESIGN | The rerouted OPTIONS path has no tests for what it now changes | `src/flask/sansio/app.py` |

---

### 🔴 1 · OPTIONS requests lose their endpoint, so blueprint hooks and endpoint checks stop applying

`src/flask/sansio/app.py:660` · Every OPTIONS request now matches one shared rule, so `request.endpoint` is `"_automatic_options"` and `request.blueprint` is `None` for any route.

The diff adds the internal rule in `App.add_url_rule` at `src/flask/sansio/app.py:660`:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",   # ← every route's OPTIONS shares this endpoint
                        **options,
                    )
                )
```

`Request.blueprint` at `src/flask/wrappers.py:173` works out the blueprint from that endpoint. Blueprint `before_request`, `after_request`, `url_value_preprocessor`, context processors and error handlers are all found through it:

```python
        endpoint = self.endpoint

        if endpoint is not None and "." in endpoint:
            return endpoint.rpartition(".")[0]
```

In this probe, a blueprint `bp` at `/api` has an `after_request` that sets `Access-Control-Allow-Origin`. That is the usual way to answer a CORS preflight per blueprint. The probe ran against both trees:

```pycon
# main
OPTIONS /api/items 200 *
request.endpoint ('bp.items', {})
# this PR
OPTIONS /api/items 200 None
request.endpoint ('_automatic_options', {})
```

One finder also showed that an app-level `before_request` allowing requests by `request.endpoint` now returns 403 to the preflight.

> 🔧 **Fix:** during an automatic OPTIONS request, `request.endpoint`, `request.blueprint` and `request.url_rule` still identify the user's route, so blueprint and endpoint-keyed hooks keep running; the automatic `Allow` response stays unchanged.

---

### 🔴 2 · A route with `defaults` now redirects other views' OPTIONS requests to itself

`werkzeug/routing/rules.py:860` · Each internal rule copies the user rule's `**options`, including `defaults`, and they all share one endpoint. Werkzeug's defaults-redirect then treats unrelated routes as aliases of each other.

In the installed werkzeug 3.1.9, `Rule.provides_defaults_for` at `werkzeug/routing/rules.py:860` matches rules only by endpoint and arguments:

```python
        return bool(
            not self.build_only
            and self.defaults
            and self.endpoint == rule.endpoint   # ← now "_automatic_options" == "_automatic_options" for any two routes
            and self != rule
            and self.arguments == rule.arguments
        )
```

The probe registers `/a/` with `defaults={"page": 1}` and `/a/<int:page>` (endpoint `a`), plus an unrelated `/b/<int:page>` (endpoint `b`):

```pycon
# main
OPTIONS /b/1 200 None
# this PR
OPTIONS /b/1 308 http://localhost/a/
```

Browsers fail a CORS preflight that gets a redirect, so `/b/1` becomes unreachable cross-origin.

> 🔧 **Fix:** an automatic OPTIONS rule can only alias, redirect to or be matched as another rule of the same user endpoint; `defaults` redirects between rules of one endpoint keep working.

---

### 🔴 3 · Two explicit configurations now send OPTIONS to the user's view instead of the automatic response

`src/flask/sansio/app.py:630` · The restructure changed which handler answers OPTIONS in two cases without saying so: a view whose `required_methods` include OPTIONS, and a route with `methods=[..., "OPTIONS"]` plus `provide_automatic_options=True`.

The reordered method handling in `App.add_url_rule` at `src/flask/sansio/app.py:630` merges `required_methods` before the automatic-options decision. Before this change the merge came after it:

```python
        methods = {item.upper() for item in methods}
        # Methods that should always be added
        methods |= set(getattr(view_func, "required_methods", ()))   # ← now seen by the check below

        if provide_automatic_options is None:
            provide_automatic_options = getattr(
                view_func, "provide_automatic_options", None
            )

            if provide_automatic_options is None:
                provide_automatic_options = (
                    "OPTIONS" not in methods
```

A finder showed that `required_methods = ["OPTIONS"]` gives `200 b'' HEAD, OPTIONS, GET` on main and `200 b'custom:OPTIONS' None` on this PR.

In the second case, the user rule keeps OPTIONS and matches before the internal rule. An explicit `provide_automatic_options=True` is then silently overridden:

```pycon
# main
OPTIONS /both 200 b'' OPTIONS, HEAD, GET
# this PR
OPTIONS /both 200 b'user-view' None
```

> 🔧 **Fix:** `provide_automatic_options=True`, and the default decision for views with `required_methods`, produce the automatic `Allow` response exactly as before; views that opt out still get OPTIONS.

---

### 🟡 4 · The sansio layer registers an endpoint that only the WSGI `Flask` class can serve

`src/flask/app.py:362` · The shared `sansio.App.add_url_rule` now adds `_automatic_options` rules, but only `Flask.__init__` registers a view for that endpoint.

The view is registered only in `Flask.__init__` at `src/flask/app.py:362`:

```python
        self.view_functions["_automatic_options"] = _options_view
```

The sansio `App` exists so that other frameworks can share Flask's registration logic; Quart is the known consumer. A finder built a minimal non-`Flask` subclass of `App`. On this PR, OPTIONS matches `_automatic_options` with no view behind it, so the lookup raises `KeyError`. On main the user's rule matched, with `provide_automatic_options=True`. Quart is not installed, so this was simulated, not run against Quart itself. The magic string also appears in three places in `src/` (`sansio/app.py`, `app.py`, `cli.py`) and once in the tests.

> 🔧 **Fix:** the layer that adds the internal rule also guarantees a handler for it (or a documented contract that subclasses must provide one), and the endpoint name is defined in one place.

---

### 🟡 5 · `rule.methods` silently drops OPTIONS, breaking `url_for(..., _method="OPTIONS")`

`src/flask/sansio/app.py:645` · User rules no longer list OPTIONS in `methods`. Any code that reads `url_map` or builds URLs by method sees a different shape, and the PR description doesn't mention it.

The rule is now built at `src/flask/sansio/app.py:645` without the OPTIONS that used to be added through `required_methods`:

```python
        rule_obj = self.url_rule_class(
            rule, methods=methods, endpoint=endpoint, **options
        )
```

```pycon
# main
url_for /b/2
# this PR
url_for BuildError
```

During an OPTIONS request, `request.url_rule.methods` is also just `{"OPTIONS"}`, and the rule has no `provide_automatic_options` attribute. Extensions that list routes from `iter_rules()` now see the extra `_automatic_options` rules.

> 🔧 **Fix:** either the user rule still advertises OPTIONS to builders and introspection, or the change is listed in `CHANGES.rst` as a breaking change to `rule.methods` and `url_for(_method="OPTIONS")`.

---

### 🟡 6 · `flask routes` writes OPTIONS into the live rule it is only meant to display

`src/flask/cli.py:1078` · `methods` is the rule's own set, not a copy, so listing routes adds OPTIONS to the live URL map.

The new row computation in `routes_command` at `src/flask/cli.py:1078`:

```python
        methods = rule.methods or set()

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")   # ← mutates the matcher's rule
```

Werkzeug reads `rule.methods` when matching. After `routes` runs in-process (CliRunner tests, programmatic invoke), the user rule claims OPTIONS. A later OPTIONS request then goes to the user's view with no `Allow` header: main returns `200 b'' POST, GET, HEAD, OPTIONS`, and this PR returns `200 b'view:OPTIONS' None`. `TestRoutes.test_all_methods` runs `routes` twice on one app, so its second assertion reads output from an already-mutated rule.

> 🔧 **Fix:** the routes command leaves `url_map` unchanged; its output still lists OPTIONS for routes with automatic options.

---

### 🟡 7 · The rerouted OPTIONS path has no tests for what it now changes

`src/flask/sansio/app.py`, `src/flask/cli.py` and `src/flask/app.py` change, and no test reaches these cases. The added `test_options_view_args` also passes on main, so it doesn't cover anything that changed from main to this PR.

| Case | Input | Expected |
|---|---|---|
| Internal rule added once per URL | `@app.get("/")` and `@app.post("/")` on werkzeug 3.1.9 | exactly one `_automatic_options` rule for `/`; this PR adds two, and the `except Exception` never runs |
| Static view resolves the right app | `_static_view` called for app1 under app2's context | serves app1's static folder (main: 200; this PR: 404) |

The blueprint hook, defaults redirect, explicit opt-in, `url_for`, sansio-subclass and `routes` mutation cases are covered by the Fix lines of #1 to #6. They are not repeated here.

> 🔧 **Fix:** each row has a test that goes red with the change reverted; the existing OPTIONS tests in `test_basic.py` and `test_views.py` keep passing.
