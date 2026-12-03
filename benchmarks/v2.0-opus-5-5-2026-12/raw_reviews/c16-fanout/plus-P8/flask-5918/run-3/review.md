## 🟠 Ship after #1, #2, #3.

Findings #1–#3 change behavior that users can see, and they must be fixed before merge. #1 and #2 come from the same cause: every automatic OPTIONS request is now routed to one shared synthetic endpoint. #4–#6 can follow in this PR or the next one.

| # |  | What | Where |
|---|---|------|-------|
| 1 | 🔴 BLOCKER | One shared endpoint lets an OPTIONS request redirect to an unrelated view's URL | `src/flask/sansio/app.py:660` |
| 2 | 🔴 BLOCKER | Automatic OPTIONS requests lose their endpoint and blueprint, so blueprint hooks stop running | `src/flask/sansio/app.py:666` |
| 3 | 🔴 BLOCKER | `flask routes` writes OPTIONS into the live rules and changes later dispatch | `src/flask/cli.py:1077` |
| 4 | 🟡 DESIGN | Dropping OPTIONS from the view's rule silently changes two public behaviors | `src/flask/sansio/app.py:630` |
| 5 | 🟡 DESIGN | The sansio base registers a rule whose view only `Flask` provides | `src/flask/app.py:362` |
| 6 | 🟡 DESIGN | None of the changed tests detects a revert, and the new behaviors are untested | `src/flask/sansio/app.py` |

---

### 🔴 1 · One shared endpoint lets an OPTIONS request redirect to an unrelated view's URL

`src/flask/sansio/app.py:660` · A CORS preflight to one route can get a 308 redirect to a different view's URL, and browsers reject preflights that redirect.

The diff adds a second rule for every route, and all of these rules share one endpoint name. The route's `**options` are copied onto it, including `defaults`:

```python
        if provide_automatic_options:
            try:
                self.url_map.add(
                    self.url_rule_class(
                        rule,
                        methods={"OPTIONS"},
                        endpoint="_automatic_options",  # ← same endpoint for every route in the app
                        **options,                        # ← carries the route's defaults
                    )
                )
```

Werkzeug treats an endpoint as one identity. `MapAdapter.get_default_redirect` (`werkzeug/routing/map.py:730`) redirects to any earlier rule on the same endpoint that has defaults and the same argument names:

```python
        for r in self.map._rules_by_endpoint[rule.endpoint]:
            ...
            if r.provides_defaults_for(rule) and r.suitable_for(values, method):
                values.update(r.defaults)  # type: ignore
                domain_part, path = r.build(values)  # type: ignore
                return self.make_redirect_url(path, query_args, domain_part=domain_part)
```

The app for this run has `@app.route("/a/", defaults={"id": 1})` on view `a` and `@app.route("/b/<int:id>")` on view `b`:

```pycon
# main
>>> app.test_client().options("/b/1")
OPTIONS /b/1 -> 200 None HEAD, OPTIONS, GET
# this PR
>>> app.test_client().options("/b/1")
OPTIONS /b/1 -> 308 http://localhost/a/ None
```

The defaults-with-pagination pattern from Flask's own docs is enough to trigger this whenever another route uses the same argument name. GET on the same URL is unaffected, so only OPTIONS breaks.

> 🔧 **Fix:** the rule that answers OPTIONS for a route never shares an endpoint with another view's rules, so redirect-by-defaults stays within one view. Same-view default redirects (`/posts/` and `/posts/<page>`) must keep working.

---

### 🔴 2 · Automatic OPTIONS requests lose their endpoint and blueprint, so blueprint hooks stop running

`src/flask/sansio/app.py:666` · On an automatic OPTIONS response, blueprint `before_request`, `after_request` and `url_value_preprocessor` hooks no longer run, and app-level hooks see a different `request.endpoint`.

The matched rule's endpoint is now the internal one:

```python
                        endpoint="_automatic_options",
```

`Request.blueprint` is derived from `self.endpoint` (`src/flask/wrappers.py:173`). `"_automatic_options"` has no `bp.` prefix, so `request.blueprints` is empty and none of the blueprint's hooks are selected. In this run, the blueprint `api` has a `POST /x` view and an `after_request` that sets `Access-Control-Allow-Origin`:

```pycon
# main
>>> app.test_client().options("/api/x")
OPTIONS /api/x -> 200 POST, OPTIONS ACAO= *
# this PR
>>> app.test_client().options("/api/x")
OPTIONS /api/x -> 200 POST, OPTIONS ACAO= None
```

A second app in this run has an app-level `before_request` that refuses any endpoint outside `("a", "b", "static")`. On main its preflights pass with 200. On this PR they get 401 with `denied: endpoint=_automatic_options`. Before the change, OPTIONS ran through the full request lifecycle as the matched view. The description presents this as an internal reorganization, not a change to that lifecycle.

> 🔧 **Fix:** during an automatic OPTIONS response, `request.endpoint`, `request.blueprint` and `request.url_rule` describe the view the URL belongs to, and that view's blueprint hooks run as they did before. An explicit OPTIONS handler keeps priority.

---

### 🔴 3 · `flask routes` writes OPTIONS into the live rules and changes later dispatch

`src/flask/cli.py:1077` · Any process that runs the routes command and then serves requests, such as a test using `CliRunner`, sends OPTIONS to the user's view instead of the automatic response.

The new loop takes the rule's own set and adds to it:

```python
        methods = rule.methods or set()          # ← the Rule's live set, not a copy

        if getattr(rule, "provide_automatic_options", False):
            methods.add("OPTIONS")               # ← mutates url_map state
```

In this run, a `POST /v` view returns `"v"`, and `routes_command` is invoked through `app.test_cli_runner()`:

```pycon
# main
before routes: ['OPTIONS', 'POST']
after routes:  ['OPTIONS', 'POST']
OPTIONS /v -> 200 
# this PR
before routes: ['POST']
after routes:  ['OPTIONS', 'POST']
OPTIONS /v -> 200 v
```

On main, the empty body is the automatic response. On this PR the view body `v` is returned instead, because the primary rule now matches OPTIONS before the internal rule. Running the command a second time also prints OPTIONS without the `add`, so repeated runs hide the mutation.

> 🔧 **Fix:** `routes_command` only reads the url map. A request made after the command runs is dispatched exactly as before it ran, and the printed method lists stay the same.

---

### 🟡 4 · Dropping OPTIONS from the view's rule silently changes two public behaviors

`src/flask/sansio/app.py:630` · Code that builds URLs with `_method="OPTIONS"` now gets a `BuildError`. Views that declare `required_methods = ["OPTIONS"]` now receive OPTIONS themselves instead of getting the automatic response.

`required_methods` is now merged before the automatic-options default is computed. Before, that default was computed first:

```python
        methods = {item.upper() for item in methods}
        # Methods that should always be added
        methods |= set(getattr(view_func, "required_methods", ()))
```

The default at `src/flask/sansio/app.py:639` now sees OPTIONS already present:

```python
            if provide_automatic_options is None:
                provide_automatic_options = (
                    "OPTIONS" not in methods
                    and self.config["PROVIDE_AUTOMATIC_OPTIONS"]
```

The app in this run has view `a` on `/a`, and view `r` on `/r` with `required_methods = ["OPTIONS"]`:

```pycon
# main
url_for OPTIONS: /a
OPTIONS /r: <automatic>
# this PR
url_for OPTIONS: BuildError
OPTIONS /r: view:OPTIONS
```

The finders also showed that `provide_automatic_options=True` combined with an explicit `"OPTIONS"` in `methods` used to answer automatically, and now calls the view. Extensions that read `rule.methods` no longer see OPTIONS on the view's rule. The diff adds no CHANGES entry for any of these, and the description only mentions the `flask routes` display.

> 🔧 **Fix:** keep each of these behaviors, or record it in CHANGES as a deliberate change with a test pinning the new answer. Building URLs and the `required_methods` precedence must not change without notice.

---

### 🟡 5 · The sansio base registers a rule whose view only `Flask` provides

`src/flask/app.py:362` · A non-`Flask` subclass of `flask.sansio.App` (Quart builds on it) gets `_automatic_options` rules with no matching view function, so OPTIONS would fail with a `KeyError` in its dispatch.

The rule is added in `sansio/app.py`, but the view is registered only in `Flask.__init__`:

```python
        self.view_functions["_automatic_options"] = _options_view
```

Both finders ran a minimal sansio subclass. On this PR, OPTIONS matched `_automatic_options` and that key was missing from `view_functions`. On main, it matched the view's own endpoint. That subclass also loses its own `provide_automatic_options` check, because the primary rule no longer carries OPTIONS. The end-to-end failure in Quart was not run, because Quart isn't installed.

> 🔧 **Fix:** the layer that adds the internal rule also guarantees a handler for it, or the rule is added only where the handler exists. Sansio subclasses keep a working OPTIONS response.

---

### 🟡 6 · None of the changed tests detects a revert, and the new behaviors are untested

`src/flask/sansio/app.py`, `src/flask/cli.py` and `src/flask/app.py` change dispatch. I checked out the base source and copied in this diff's tests. `test_options_view_args`, `test_app_freed_on_zero_refcount` and `TestRoutes` all passed (`8 passed`). These cases are not covered:

| Case | Input | Expected |
|---|---|---|
| `required_methods` contains OPTIONS | view with `required_methods = ["OPTIONS"]`, `OPTIONS` request | the behavior decided in #4, pinned by an assertion |
| URL building with the OPTIONS method | `url_for("a", _method="OPTIONS")` | builds `/a`, or a CHANGES entry and a test for the new error |
| Explicit `provide_automatic_options=True` with OPTIONS in `methods` | `add_url_rule("/x", methods=["GET", "OPTIONS"], provide_automatic_options=True)` | the chosen precedence is asserted |
| Static files served through `_static_view` | `GET /static/<file>` on an app subclass that overrides `send_static_file` | the override serves the file, and the app is still freed at zero refcount |

> 🔧 **Fix:** each row has a test that fails with the change reverted, or one pinning the newly chosen behavior. The existing OPTIONS and routes tests keep passing.
